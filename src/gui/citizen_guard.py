"""Citizen Guard while the app runs (5.0.0): the watch on the game's
telemetry service, and the evidence it keeps.

``CitizenGuard`` is built by MainWindow beside Safe Citizen and fed the same
telemetry snapshots (``set_telemetry``). Every ``LOOK_MS`` a look on a pool
thread reads Windows' connection table, names the programs on the service
and reads each channel's user.cfg and profile (``citizen_guard.read_exposure``);
``_take_look`` turns that into the exposure check's warnings, the tamper
alert and the connection watch's alert for a program nobody trusted. The key
check (``key_state.KeyWatch``) and the impossible death watch the snapshots
(``citizen_guard.EventCheck``). Each finding becomes an incident folder
(``incidents.py``): a report, the telemetry of the 30 s before and 10 s after,
and the screen clip of the same seconds (``ClipRecorder``) when Save clip is
on, which its key also saves.

What it never does: stop anything by itself, send anything anywhere, or
touch the game but for the two user.cfg lines the player asks it to write
(Fix, Turn off). Every finding is worded as something to look into.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from PyQt6.QtCore import QBuffer, QIODevice, QObject, QRunnable, Qt, QThreadPool, QTimer, pyqtSignal

from src.utils import citizen_guard as cg
from src.utils import incidents
from src.utils.i18n import tr
from src.utils.settings import AppSettings

logger = logging.getLogger(__name__)

LOOK_MS = 3000
CLIP_FPS = 15
CLIP_HEIGHT = 1080
JPEG_QUALITY = 70
TELEMETRY_PORT = 2942

# How the tab's card stands (``status``).
STATUS_OFF = "off"
STATUS_ON = "on"
STATUS_WARNING = "warning"
STATUS_NO_TELEMETRY = "no_telemetry"

# The voice lines (``safe_citizen.LINES``).
LINE_UNKNOWN = "guard_unknown_program"
LINE_POWER_OFF = "guard_power_off"
LINE_SETTINGS = "guard_settings_changed"

# Alert looks: amber for a program, red for an event or a change.
AMBER = "amber"
RED = "red"

_EVENT_TITLES = {
    cg.POWER_OFF: "Power off", cg.LEFT_SEAT: "Seat left", "died": "Died from full health",
    cg.TAMPER: "Telemetry settings changed", cg.CLIP: "Clip",
}
_SETTING_NAMES = {
    "actions_cfg": ("Game Telemetry Actions", "user.cfg"),
    "actions_profile": ("Game Telemetry Actions", "the game's options"),
    "external_cfg": ("Local Services Access: External", "user.cfg"),
    "external_profile": ("Local Services Access: External", "the game's options"),
}


@dataclass
class SeenProgram:
    """A program (or a device on the network) on the telemetry service."""
    program: cg.Program
    known: Optional[cg.KnownProgram]
    trusted: bool
    since: float                 # Unix time first seen

    @property
    def key(self) -> str:
        return self.program.remote or self.program.path.lower() or f"pid:{self.program.pid}"

    @property
    def name(self) -> str:
        if self.known is not None:
            return self.known.name
        if self.program.remote:
            return tr("citizen_guard.network_device", address=self.program.remote)
        return self.program.file_name or tr("citizen_guard.unknown_file", pid=self.program.pid)

    @property
    def unknown(self) -> bool:
        return self.known is None and not self.trusted


class _Task(QRunnable):
    def __init__(self, work: Callable, done: Callable):
        super().__init__()
        self._work, self._done = work, done

    def run(self) -> None:
        try:
            result = self._work()
        except Exception:  # noqa: BLE001 (a look that fails is logged, never raised)
            logger.exception("Citizen Guard: a look failed")
            result = None
        self._done(result)


def _look(root: str, active: str, own_pid: int) -> dict:
    """What a look finds, on a pool thread."""
    from src.utils.install_scanner import channel_dirs
    from src.utils.win_connections import file_signer, program_path, telemetry_connections
    view = telemetry_connections(TELEMETRY_PORT)
    programs = []
    for pid, remote in view.clients:
        path = "" if remote else program_path(pid)
        programs.append(cg.Program(pid, path, file_signer(path) if path else "", remote))
    exposures = {}
    active_dir = None
    if root:
        for folder in channel_dirs(Path(root)):
            live = view.listens_everywhere if view.listening and folder.name == active else None
            exposures[folder.name] = cg.read_exposure(folder, external_live=live)
            if folder.name == active:
                active_dir = folder
    return {"view": view, "programs": programs, "exposures": exposures,
            "bindings": cg.watched_bindings(active_dir), "own_pid": own_pid}


class _EncodeTask(QRunnable):
    def __init__(self, image, when: float, add: Callable):
        super().__init__()
        self._image, self._when, self._add = image, when, add

    def run(self) -> None:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if self._image.save(buffer, "JPG", JPEG_QUALITY):
            self._add(self._when, bytes(buffer.data()))


class ClipRecorder(QObject):
    """The last seconds of the game's screen, as JPEG frames in memory, while
    the game runs. ``save`` writes the frames between two times as an MP4 on
    a pool thread. Its tick also looks at the Save clip key while the game is
    in front, which keeps the hotkey's message from it."""

    saved = pyqtSignal(str, bool)

    def __init__(self, tick: Optional[Callable] = None, parent=None):
        super().__init__(parent)
        self._lock = threading.Lock()
        self._frames: deque = deque()
        self._keep_s = 30.0 + cg.RECORD_AFTER_S + 2
        self._on_tick = tick
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        self._timer = QTimer(self)
        self._timer.setInterval(int(1000 / CLIP_FPS))
        self._timer.timeout.connect(self._tick)
        self._busy = 0

    @property
    def active(self) -> bool:
        return self._timer.isActive()

    def set_active(self, on: bool, seconds: int) -> None:
        self._keep_s = seconds + cg.RECORD_AFTER_S + 2
        if on and not self._timer.isActive():
            self._timer.start()
        elif not on and self._timer.isActive():
            self._timer.stop()
            with self._lock:
                self._frames.clear()

    def _tick(self) -> None:
        if self._on_tick is not None:
            self._on_tick()
        from src.gui.game_screen import running_game_screen
        screen = running_game_screen()
        if screen is None or self._busy > 3:
            return
        from src.gui.screen_grab import grab
        size = screen.geometry()
        image = grab(screen, 0, 0, size.width(), size.height())
        if image.isNull():
            return
        if image.height() > CLIP_HEIGHT:
            image = image.scaledToHeight(CLIP_HEIGHT, Qt.TransformationMode.FastTransformation)
        self._busy += 1
        self._pool.start(_EncodeTask(image, time.monotonic(), self._add))

    def _add(self, when: float, jpeg: bytes) -> None:
        with self._lock:
            self._busy -= 1
            self._frames.append((when, jpeg))
            while self._frames and self._frames[-1][0] - self._frames[0][0] > self._keep_s:
                self._frames.popleft()

    def frames(self, start: float, end: float) -> list:
        with self._lock:
            return sorted(frame for frame in self._frames if start <= frame[0] <= end)

    def save(self, path: Path, start: float, end: float) -> bool:
        """Write the frames from *start* to *end* to *path* on a pool thread.
        False when there are none."""
        frames = self.frames(start, end)
        if not frames:
            return False
        from src.utils.clip_encoder import write_clip

        def work():
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            return write_clip(Path(path), frames, CLIP_FPS)

        self._pool.start(_Task(work, lambda ok: self.saved.emit(str(path), bool(ok))))
        return True

    def shut_down(self) -> None:
        self._timer.stop()
        self._pool.waitForDone(20000)


@dataclass
class _Pending:
    kind: str
    event: str
    title: str
    at: float
    wall: float
    lines: list


class CitizenGuard(QObject):
    """Citizen Guard while the app runs. MainWindow hands it the telemetry
    (``set_telemetry``) and the settings when they change (``reload_settings``)."""

    changed = pyqtSignal()               # the tab reads the state again
    alert = pyqtSignal(str, str, list)   # look (AMBER or RED), title, lines
    _looked = pyqtSignal(object)

    def __init__(self, actions_in_use: Callable[[], bool] = lambda: False,
                 player=None, key_watch=None, parent=None):
        super().__init__(parent)
        from src.gui.global_hotkey import GlobalHotkey
        from src.gui.safe_citizen import VoicePlayer
        from src.utils.key_state import KeyWatch
        self._actions_in_use = actions_in_use
        self.recorder = cg.FlightRecorder()
        self.keys = cg.KeyLog()
        self.events = cg.EventCheck(self.keys, self.recorder)
        self.key_watch = key_watch or KeyWatch(self.keys.pressed)
        self.exposure_watch = cg.ExposureWatch(AppSettings.get_citizen_guard_seen())
        self.player = player or VoicePlayer(parent=self)
        self.clips = ClipRecorder(tick=self._check_clip_key, parent=self)
        self.clips.saved.connect(self._clip_saved)
        self.hotkey = GlobalHotkey(self)
        self.hotkey.activated.connect(self.save_hotkey_clip)
        self.hotkey_problem = ""
        self.exposure = cg.Exposure()
        self.exposures: dict = {}
        self.warnings: list = []
        self.tampers: list = []
        self.programs: dict = {}         # key -> SeenProgram, connected now
        self.view = None
        self.live = False
        self._alerted: set = set()
        self._pending: list = []
        self._looking = False
        self._looked.connect(self._take_look)
        self._timer = QTimer(self)
        self._timer.setInterval(LOOK_MS)
        self._timer.timeout.connect(self.look)
        self.reload_settings()

    # -- settings --------------------------------------------------------------

    @property
    def on(self) -> bool:
        return (AppSettings.get_feature_on(AppSettings.FEATURE_CITIZEN_GUARD)
                and AppSettings.get_citizen_guard_switch(AppSettings.CITIZEN_GUARD_ON))

    @staticmethod
    def row(key: str) -> bool:
        return AppSettings.citizen_guard_row_on(key)

    @property
    def wants_telemetry(self) -> bool:
        return self.row(AppSettings.CITIZEN_GUARD_KEY_CHECK) or self.row(
            AppSettings.CITIZEN_GUARD_IMPOSSIBLE_DEATH)

    def reload_settings(self) -> None:
        self.player.voice = AppSettings.get_safe_citizen_voice()
        self.player.volume = AppSettings.get_safe_citizen_volume()
        self.events.key_check = self.row(AppSettings.CITIZEN_GUARD_KEY_CHECK)
        self.events.impossible_death = self.row(AppSettings.CITIZEN_GUARD_IMPOSSIBLE_DEATH)
        looks = (self.row(AppSettings.CITIZEN_GUARD_EXPOSURE)
                 or self.row(AppSettings.CITIZEN_GUARD_CONNECTIONS) or self.events.key_check)
        if looks and not self._timer.isActive():
            self._timer.start()
            QTimer.singleShot(0, self.look)
        elif not looks:
            self._timer.stop()
            self.programs, self.warnings, self.view = {}, [], None
        if self.events.key_check:
            self.key_watch.start()
        else:
            self.key_watch.stop()
        clip = self.row(AppSettings.CITIZEN_GUARD_SAVE_CLIP)
        self.clips.set_active(clip, AppSettings.get_citizen_guard_clip_seconds())
        sequence = AppSettings.get_citizen_guard_clip_hotkey() if clip else ""
        self.hotkey_problem = self.hotkey.register(sequence) if sequence else ""
        if not sequence:
            self.hotkey.unregister()
        if not self.on:
            self.tampers = []
        self._sync_warnings()
        self.changed.emit()

    # -- the status for the tab ------------------------------------------------

    def status(self) -> str:
        if not self.on:
            return STATUS_OFF
        if self.warnings or self.tampers:
            return STATUS_WARNING
        if self.wants_telemetry and not self.live:
            return STATUS_NO_TELEMETRY
        return STATUS_ON

    def incident_count(self) -> int:
        return len(incidents.list_incidents(AppSettings.get_incidents_dir()))

    # -- the look --------------------------------------------------------------

    def look(self) -> None:
        if self._looking:
            return
        self._looking = True
        root = AppSettings.get_sc_install_root() or ""
        active = AppSettings.get_active_channel()
        own = os.getpid()
        QThreadPool.globalInstance().start(_Task(
            lambda: _look(root, active, own), self._looked.emit))

    def _take_look(self, result) -> None:
        self._looking = False
        if result is None or not self.on:
            return
        self.view = result["view"]
        self.keys.set_bindings(result["bindings"])
        self.key_watch.set_bindings(result["bindings"])
        self.exposures = result["exposures"]
        self.exposure = self.exposures.get(AppSettings.get_active_channel(), cg.Exposure())
        if self.row(AppSettings.CITIZEN_GUARD_EXPOSURE):
            for channel, exposure in self.exposures.items():
                for tamper in self.exposure_watch.look(channel, exposure):
                    self._tampered(tamper)
            AppSettings.set_citizen_guard_seen(self.exposure_watch.remembered)
        self._take_programs(result["programs"], result["own_pid"])
        self._sync_warnings()
        self.changed.emit()

    def _take_programs(self, found: list, own_pid: int) -> None:
        trusted = AppSettings.get_citizen_guard_trusted()
        now = {}
        for program in found:
            known = cg.known_program(program, own_pid)
            seen = SeenProgram(program, known, cg.is_trusted(program, trusted), time.time())
            old = self.programs.get(seen.key)
            if old is not None:
                seen.since = old.since
            now[seen.key] = seen
        self.programs = now
        if not self.row(AppSettings.CITIZEN_GUARD_CONNECTIONS):
            return
        for seen in now.values():
            if seen.unknown and seen.key not in self._alerted:
                self._alerted.add(seen.key)
                AppSettings.set_citizen_guard_actions_kept(False)   # something changed
                logger.info("Citizen Guard: a program nobody trusted connected: %s",
                            seen.program.path or seen.program.remote)
                signed = (tr("citizen_guard.signed_by", signer=seen.program.signer)
                          if seen.program.signer else tr("citizen_guard.not_signed"))
                actions = tr("citizen_guard.actions_on" if self.exposure.actions
                             else "citizen_guard.actions_off")
                self.alert.emit(AMBER, tr("citizen_guard.alert_unknown_title"),
                                [f"{seen.name}  ·  {signed}", actions,
                                 tr("citizen_guard.alert_unknown_hint")])
                self.player.say("guard.unknown", LINE_UNKNOWN)

    def actions_in_use(self) -> bool:
        """Something the player uses needs Game Telemetry Actions: Smart
        Citizen's own buttons, or a known or trusted program on the service."""
        if self._actions_in_use():
            return True
        return any(seen.trusted or (seen.known is not None and seen.known.id != cg.SMART_CITIZEN)
                   for seen in self.programs.values())

    def _sync_warnings(self) -> None:
        if not self.row(AppSettings.CITIZEN_GUARD_EXPOSURE):
            self.warnings = []
            return
        self.warnings = cg.warnings(self.exposure, self.actions_in_use(),
                                    AppSettings.get_citizen_guard_actions_kept())

    # -- the tamper watch ------------------------------------------------------

    def _tampered(self, tamper: cg.Tamper) -> None:
        self.tampers.append(tamper)
        AppSettings.set_citizen_guard_actions_kept(False)
        name, where = _SETTING_NAMES.get(tamper.setting, (tamper.setting, ""))
        logger.warning("Citizen Guard: %s was turned on in %s (%s), not by Smart Citizen",
                       name, where, tamper.channel)
        self._save_incident(cg.TAMPER, cg.TAMPER, [
            f"Event: {name} was turned on in {where} ({tamper.channel}), not by Smart Citizen.",
            "If you changed it yourself, this is nothing to worry about."])
        self.alert.emit(RED, tr("citizen_guard.alert_tamper_title"),
                        [tr("citizen_guard.alert_tamper_where",
                            setting=tr(f"citizen_guard.setting_{tamper.setting.split('_')[0]}"),
                            where=tr(f"citizen_guard.where_{tamper.setting.split('_')[1]}"),
                            channel=tamper.channel),
                         tr("citizen_guard.alert_tamper_hint")])
        self.player.say("guard.settings", LINE_SETTINGS, first=True)

    def it_was_me(self) -> None:
        self.tampers = []
        self.changed.emit()

    def fix_tampers(self) -> list:
        """Undo what the tamper alert found; the files that could not be
        changed."""
        failed = []
        if any(t.setting.startswith("external") for t in self.tampers):
            failed += self.fix_local_only()
        if any(t.setting.startswith("actions") for t in self.tampers):
            failed += self.turn_off_actions()
        self.tampers = []
        self.changed.emit()
        return failed

    def fix_local_only(self) -> list:
        from src.utils.user_cfg import set_cfg_value_in_installed_channels
        failed = set_cfg_value_in_installed_channels(cg.EXTERNAL_KEY, "0")
        logger.info("Citizen Guard: Fix set Local Only in user.cfg")
        QTimer.singleShot(0, self.look)
        return failed

    def turn_off_actions(self) -> list:
        from src.utils.user_cfg import set_cfg_value_in_installed_channels
        failed = set_cfg_value_in_installed_channels(cg.ACTIONS_KEY, "0")
        logger.info("Citizen Guard: turned Game Telemetry Actions off in user.cfg")
        QTimer.singleShot(0, self.look)
        return failed

    def keep_actions_on(self) -> None:
        AppSettings.set_citizen_guard_actions_kept(True)
        self._sync_warnings()
        self.changed.emit()

    # -- the programs ----------------------------------------------------------

    def trust(self, seen: SeenProgram) -> None:
        if not seen.program.path:
            return
        trusted = [t for t in AppSettings.get_citizen_guard_trusted()
                   if t.path.lower() != seen.program.path.lower()]
        trusted.append(cg.Trusted(seen.program.path, seen.program.signer))
        AppSettings.set_citizen_guard_trusted(trusted)
        seen.trusted = True
        logger.info("Citizen Guard: trusted %s", seen.program.path)
        self._sync_warnings()
        self.changed.emit()

    def forget(self, path: str) -> None:
        AppSettings.set_citizen_guard_trusted(
            [t for t in AppSettings.get_citizen_guard_trusted() if t.path.lower() != path.lower()])
        self._alerted.discard(path.lower())
        for seen in self.programs.values():
            if seen.program.path.lower() == path.lower():
                seen.trusted = False
        self._sync_warnings()
        self.changed.emit()

    def close_program(self, seen: SeenProgram) -> bool:
        from src.utils.win_connections import close_program, is_game_file
        if seen.known is not None or seen.program.remote or is_game_file(seen.program.path):
            return False
        done = close_program(seen.program.pid, seen.program.path)
        logger.info("Citizen Guard: Close program %s: %s", seen.program.path,
                    "closed" if done else "Windows refused")
        QTimer.singleShot(500, self.look)
        return done

    # -- the telemetry ---------------------------------------------------------

    def set_telemetry(self, status: str, snapshot) -> None:
        from src.gui.sco_telemetry import STATUS_LIVE
        live = status == STATUS_LIVE and snapshot is not None
        if live != self.live:
            self.live = live
            self.changed.emit()
        if not self.on or not self.wants_telemetry:
            return
        if not live:
            self.events.reset()
            return
        now = time.monotonic()
        self.recorder.take(snapshot, now)
        for finding in self.events.take(snapshot, now):
            self._found(finding)

    def _found(self, finding: cg.Finding) -> None:
        if finding.pressed == "smart_citizen":
            logger.info("Citizen Guard: %s came from Smart Citizen's own button", finding.event)
            return
        connected = [seen for seen in self.programs.values()
                     if seen.known is None or seen.known.id != cg.SMART_CITIZEN]
        explained = any(seen.trusted or (seen.known is not None and seen.known.can_destroy)
                        for seen in connected)
        lines = []
        if finding.kind == cg.KEY_CHECK:
            actions = ", ".join(cg.EVENT_ACTIONS[finding.event])
            window = cg.LOOK_BACK_S[finding.event]
            lines.append(f"Event: {_EVENT_TITLES[finding.event].lower()} (from game telemetry)")
            lines.append(f"Your bound keys and joystick buttons for {actions}: "
                         f"no press in the {window:.0f} s before")
        else:
            lines.append("Event: died with health, shields and hull full in the seconds before, "
                         "no damage seen and no downed state (from game telemetry)")
        lines += [f"{name}: {value}" for name, value in finding.details if value]
        self._save_incident(finding.kind, finding.event, lines, at=finding.at)
        if explained:
            logger.info("Citizen Guard: %s with a known or trusted program connected: "
                        "saved with no alert", finding.event)
            return
        unknown = [seen.name for seen in connected if seen.unknown]
        if finding.kind == cg.KEY_CHECK:
            title = tr(f"citizen_guard.alert_{finding.event}_title")
            body = [tr("citizen_guard.alert_not_pressed")]
        else:
            title = tr("citizen_guard.alert_died_title")
            body = [tr("citizen_guard.alert_died_line")]
        if unknown:
            body.append(tr("citizen_guard.alert_connected", programs=", ".join(unknown)))
        body.append(tr("citizen_guard.alert_saved"))
        self.alert.emit(RED, title, body)
        if finding.event == cg.POWER_OFF:
            self.player.say("guard.power", LINE_POWER_OFF, first=True)

    # -- incidents ---------------------------------------------------------------

    def _save_incident(self, kind: str, event: str, lines: list,
                       at: Optional[float] = None) -> None:
        at = time.monotonic() if at is None else at
        pending = _Pending(kind, event, _EVENT_TITLES.get(event, event), at,
                           time.time() - (time.monotonic() - at), lines)
        self._pending.append(pending)
        QTimer.singleShot(int(cg.RECORD_AFTER_S * 1000), lambda p=pending: self._finish(p))

    def _finish(self, pending: _Pending) -> None:
        if pending not in self._pending:
            return
        self._pending.remove(pending)
        root = AppSettings.get_incidents_dir()
        try:
            folder = incidents.new_folder(root, pending.title, pending.wall)
        except OSError as error:
            logger.warning("Citizen Guard: could not make an incident folder in %s: %s",
                           root, error)
            return
        frames = self.recorder.between(pending.at - cg.RECORD_BEFORE_S,
                                       pending.at + cg.RECORD_AFTER_S)
        clip = False
        if self.row(AppSettings.CITIZEN_GUARD_SAVE_CLIP):
            clip = self.clips.save(folder / incidents.CLIP_FILE,
                                   pending.at - AppSettings.get_citizen_guard_clip_seconds(),
                                   pending.at + cg.RECORD_AFTER_S)
        try:
            incidents.write_telemetry(folder, cg.frames_json(frames, pending.at))
            incidents.write_report(folder, self.report_lines(pending, frames, clip))
        except OSError as error:
            logger.warning("Citizen Guard: could not write the incident in %s: %s",
                           folder, error)
        incidents.prune(root)
        logger.info("Citizen Guard: incident saved in %s", folder)
        self.changed.emit()

    def report_lines(self, pending: _Pending, frames: list, clip: bool) -> list:
        """The report, in English for CIG's support."""
        from src.utils.version import get_version
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(pending.wall))
        utc = time.strftime("%H:%M:%S", time.gmtime(pending.wall))
        lines = ["Smart Citizen incident report",
                 "Note: this is what Smart Citizen saw, not proof of an attack. It may be",
                 "a game bug, a server problem, lag or another tool on this PC.", "",
                 f"Time: {stamp} (UTC {utc})", *pending.lines, "",
                 "Programs connected to game telemetry:"]
        programs = list(self.programs.values())
        if not programs:
            lines.append(" - none seen")
        for seen in programs:
            if seen.known is not None and seen.known.id == cg.SMART_CITIZEN:
                lines.append(f" - Smart Citizen {get_version()} (this app)")
                continue
            kind = ("known" if seen.known is not None else "trusted by you" if seen.trusted
                    else "not trusted")
            where = seen.program.remote or seen.program.path or f"process {seen.program.pid}"
            signed = f"signed by {seen.program.signer}" if seen.program.signer else "not signed"
            since = time.strftime("%H:%M:%S", time.localtime(seen.since))
            lines.append(f" - {seen.name}, {where}, {signed}, {kind}, seen from {since}")
        exposure = self.exposure
        lines += ["",
                  f"Game Telemetry Actions: {'on' if exposure.actions else 'off'} · "
                  f"Local Services Access: {'External' if exposure.external else 'Local Only'}",
                  f"Channel: {AppSettings.get_active_channel()}"]
        shard = next((item[2].game.shard for item in reversed(frames)
                      if item[2].game is not None and getattr(item[2].game, "shard", None)), "")
        if shard:
            lines.append(f"Shard: {shard}")
        lines += ["", "Timeline (from game telemetry, seconds from the event)"]
        lines += [f"  {line}" for line in cg.timeline(frames, pending.at)] or ["  no telemetry"]
        lines += ["", "Files in this folder:", f"  {incidents.REPORT_FILE} (this text)",
                  f"  {incidents.TELEMETRY_FILE} (every telemetry frame, "
                  f"{cg.RECORD_BEFORE_S:.0f} s before and {cg.RECORD_AFTER_S:.0f} s after)"]
        if clip:
            lines.append(f"  {incidents.CLIP_FILE} (the screen, "
                         f"{AppSettings.get_citizen_guard_clip_seconds()} s before and "
                         f"{cg.RECORD_AFTER_S:.0f} s after)")
        return lines

    # -- Save clip -------------------------------------------------------------

    def _check_clip_key(self) -> None:
        from src.gui.game_screen import find_game_window
        from src.gui.global_hotkey import foreground_window
        try:
            in_front = find_game_window() and foreground_window() == find_game_window()
        except OSError:
            in_front = False
        if in_front:
            self.hotkey.check_keys()
        else:
            self.hotkey.forget_keys()

    def save_hotkey_clip(self) -> None:
        if not self.row(AppSettings.CITIZEN_GUARD_SAVE_CLIP):
            return
        now = time.monotonic()
        folder = AppSettings.get_incidents_dir() / incidents.CLIPS_FOLDER
        name = time.strftime("%Y-%m-%d %H-%M-%S", time.localtime()) + ".mp4"
        if self.clips.save(folder / name, now - AppSettings.get_citizen_guard_clip_seconds(), now):
            logger.info("Citizen Guard: saving a clip to %s", folder / name)
        else:
            logger.info("Citizen Guard: Save clip pressed, but no frames yet "
                        "(is the game running?)")

    def _clip_saved(self, path: str, ok: bool) -> None:
        if ok:
            logger.info("Citizen Guard: clip saved: %s", path)
            if Path(path).parent.name == incidents.CLIPS_FOLDER:
                incidents.prune_clips(Path(path).parent)
        self.changed.emit()

    # -- ending ----------------------------------------------------------------

    def shut_down(self) -> None:
        self._timer.stop()
        for pending in list(self._pending):
            self._finish(pending)
        self.key_watch.stop()
        self.hotkey.unregister()
        self.clips.shut_down()
        self.player.stop()
