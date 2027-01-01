"""Citizen Guard's incident folders (5.0.0). Qt-free and settings-free.

Each incident is a folder of its own under ``{user data}\\incidents``, named
by its time and what happened (``2026-12-30 21-14-03 Power off``), holding
``report.txt`` (what was seen, for a support ticket), ``telemetry.json``
(the recorded frames) and ``clip.mp4`` when the clip recorder was on. A clip
saved by its key goes in ``incidents\\Clips``. The newest ``KEEP_INCIDENTS``
folders are kept. Nothing here is sent anywhere: the player attaches what
they choose. Paths in a report name the Windows user as "you".
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from src.utils.atomic_io import atomic_write_text

logger = logging.getLogger(__name__)

INCIDENTS_FOLDER = "incidents"
CLIPS_FOLDER = "Clips"
REPORT_FILE = "report.txt"
TELEMETRY_FILE = "telemetry.json"
CLIP_FILE = "clip.mp4"
KEEP_INCIDENTS = 50
KEEP_CLIPS = 50
SUPPORT_URL = "https://support.robertsspaceindustries.com/hc/en-us/requests/new"
_FOLDER_TIME = "%Y-%m-%d %H-%M-%S"
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True)
class Incident:
    folder: Path
    title: str               # what happened, from the folder's name
    when: float              # the folder's time, Unix

    @property
    def report(self) -> Path:
        return self.folder / REPORT_FILE

    @property
    def clip(self) -> Optional[Path]:
        path = self.folder / CLIP_FILE
        return path if path.exists() else None


def incidents_dir(data_root: Path) -> Path:
    return Path(data_root) / INCIDENTS_FOLDER


def new_folder(root: Path, title: str, when: Optional[float] = None) -> Path:
    """Make the folder for one incident: its time and *title* (kept safe for
    Windows), with a number after it when that time is taken."""
    stamp = time.strftime(_FOLDER_TIME, time.localtime(time.time() if when is None else when))
    name = f"{stamp} {_UNSAFE.sub('', title).strip()[:60]}".strip()
    folder = Path(root) / name
    number = 2
    while folder.exists():
        folder = Path(root) / f"{name} ({number})"
        number += 1
    folder.mkdir(parents=True)
    return folder


def list_incidents(root: Path) -> list:
    """The incidents, newest first. Folders that are not one are left out."""
    found = []
    try:
        entries = list(Path(root).iterdir())
    except OSError:
        return []
    for entry in entries:
        if not entry.is_dir() or entry.name == CLIPS_FOLDER:
            continue
        try:
            when = time.mktime(time.strptime(entry.name[:19], _FOLDER_TIME))
        except ValueError:
            continue
        title = re.sub(r" \(\d+\)$", "", entry.name[20:])
        found.append(Incident(entry, title, when))
    return sorted(found, key=lambda incident: (incident.when, incident.folder.name), reverse=True)


def prune(root: Path, keep: int = KEEP_INCIDENTS) -> list:
    """Delete all but the newest *keep* incidents; the ones deleted."""
    gone = []
    for incident in list_incidents(root)[keep:]:
        if delete(incident.folder):
            gone.append(incident.folder)
    return gone


def delete(folder: Path) -> bool:
    try:
        shutil.rmtree(folder)
        return True
    except OSError as error:
        logger.warning("Citizen Guard: could not delete %s: %s", folder, error)
        return False


def prune_clips(folder: Path, keep: int = KEEP_CLIPS) -> None:
    try:
        clips = sorted(Path(folder).glob("*.mp4"), key=lambda path: path.name, reverse=True)
    except OSError:
        return
    for old in clips[keep:]:
        try:
            old.unlink()
        except OSError as error:
            logger.warning("Citizen Guard: could not delete %s: %s", old, error)


def hide_user(text: str, home: Optional[str] = None) -> str:
    """*text* with the Windows user's own folder and name written "you"."""
    home = home if home is not None else os.path.expanduser("~")
    user = Path(home).name
    if home and len(home) > 3:
        text = re.sub(re.escape(home), lambda _m: str(Path(home).parent / "you"), text,
                      flags=re.IGNORECASE)
    if user and len(user) > 2:
        text = re.sub(rf"(?<![\w]){re.escape(user)}(?![\w])", "you", text, flags=re.IGNORECASE)
    return text


def write_report(folder: Path, lines: Iterable[str]) -> Path:
    path = Path(folder) / REPORT_FILE
    atomic_write_text(path, hide_user("\n".join(lines) + "\n"))
    return path


def write_telemetry(folder: Path, frames: list) -> Path:
    path = Path(folder) / TELEMETRY_FILE
    atomic_write_text(path, hide_user(json.dumps({"version": 1, "frames": frames}, indent=1)))
    return path
