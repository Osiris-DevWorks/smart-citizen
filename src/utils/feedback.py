"""Send Feedback: a player's bug report or idea, posted to the Smart Citizen
feedback channel on Discord through a webhook, with no account needed.

The webhook's address is not in the source, which is public: the release and
preview builds hand ``scripts/build/build_exe.py`` the ``FEEDBACK_WEBHOOK_URL``
repository secret, which it writes into the git-ignored
``src/utils/_build_info.py`` for that build only. A build without it, such as
a run from source, sends nothing: the dialog offers the feedback channel in
the browser instead. ``SMART_CITIZEN_FEEDBACK_WEBHOOK`` in the environment
takes its place, for trying it out.

Qt-free, so the payload and the limits are tested without a window.
"""

from __future__ import annotations

import json
import os
import platform
import re
import time
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Optional

# The channel a build without a webhook opens instead (the footer's Discord logo).
FEEDBACK_CHANNEL_URL = "https://discord.com/channels/1438175448420057323/1472394204347895890"

WEBHOOK_ENV = "SMART_CITIZEN_FEEDBACK_WEBHOOK"

KIND_BUG = "bug"
KIND_IDEA = "idea"

# Discord's limits: an embed's title 256, its description 4096 characters.
TITLE_MAX = 200
DETAILS_MAX = 3500
# The log goes as a file, its last part only: Discord takes 10 MB a message
# with no boost, and the end of the log is where the problem is.
LOG_MAX_BYTES = 2 * 1024 * 1024
# A light limit, so a stray loop of clicks can't flood the channel: one send a
# minute and DAILY_LIMIT a day from this PC. It can't stop someone who pulls the
# webhook out of the exe; the answer to that is a new webhook (and the secret).
SEND_GAP_S = 60
DAILY_LIMIT = 5
DAY_S = 24 * 60 * 60
REQUEST_TIMEOUT_S = 20

_EMBED_COLOR = {KIND_BUG: 0xD9534F, KIND_IDEA: 0xB4985F}
_KIND_HEADING = {KIND_BUG: "Bug report", KIND_IDEA: "Idea"}
_WEBHOOK_RE = re.compile(r"^https://(?:\w+\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+$")

def webhook_url() -> Optional[str]:
    """The webhook this build posts to, or None when it has none."""
    url = os.environ.get(WEBHOOK_ENV, "").strip()
    if not url:
        try:
            from src.utils._build_info import FEEDBACK_WEBHOOK as url
        except ImportError:
            return None
    url = (url or "").strip()
    return url if _WEBHOOK_RE.match(url) else None


@dataclass
class Feedback:
    kind: str
    title: str
    details: str
    app_details: dict
    log_text: Optional[str] = None


def app_details(version: str, portable: bool, language: str, channel: str,
                view: str) -> dict:
    """What goes under the player's text when they leave the box ticked."""
    return {
        "Smart Citizen": f"{version} ({'portable' if portable else 'installed'})",
        "Windows": platform.version() or platform.platform(),
        "Language": language,
        "Channel": channel,
        "View": view,
    }


def recent_sends(sent_at: list, now: Optional[float] = None) -> list:
    """The send times (epoch seconds) of the last day, oldest first. A time
    ahead of the clock (a clock moved back) is dropped, so it can't block."""
    now = time.time() if now is None else now
    return sorted(t for t in sent_at
                  if isinstance(t, (int, float)) and now - DAY_S < t <= now)


def seconds_until_next_send(sent_at: list, now: Optional[float] = None) -> int:
    """0 when a send is allowed now, else the seconds left to wait."""
    now = time.time() if now is None else now
    recent = recent_sends(sent_at, now)
    if not recent:
        return 0
    waits = [SEND_GAP_S - (now - recent[-1])]
    if len(recent) >= DAILY_LIMIT:
        waits.append(recent[-DAILY_LIMIT] + DAY_S - now)
    return max(0, int(max(waits) + 0.999))


def build_payload(feedback: Feedback) -> dict:
    """The webhook's JSON: one embed, no pings (a player's text can't @everyone)."""
    kind = feedback.kind if feedback.kind in _KIND_HEADING else KIND_BUG
    embed = {
        "title": f"{_KIND_HEADING[kind]}: {feedback.title.strip()[:TITLE_MAX]}",
        "description": feedback.details.strip()[:DETAILS_MAX] or "(no details)",
        "color": _EMBED_COLOR[kind],
    }
    if feedback.app_details:
        embed["fields"] = [
            {"name": name, "value": str(value)[:1024] or "-", "inline": True}
            for name, value in feedback.app_details.items()
        ]
    return {
        "username": "Smart Citizen Feedback",
        "embeds": [embed],
        "allowed_mentions": {"parse": []},
    }


def log_tail(text: str) -> bytes:
    """The end of the log, at most LOG_MAX_BYTES, cut at a line start."""
    data = text.encode("utf-8", errors="replace")
    if len(data) <= LOG_MAX_BYTES:
        return data
    data = data[-LOG_MAX_BYTES:]
    cut = data.find(b"\n")
    return data[cut + 1:] if 0 <= cut < 4096 else data


def _multipart(payload: dict, log: bytes) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
        "Content-Type: application/json\r\n\r\n".encode() + json.dumps(payload).encode() + b"\r\n",
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; "
        "filename=\"smart_citizen.log\"\r\nContent-Type: text/plain\r\n\r\n".encode()
        + log + b"\r\n",
        f"--{boundary}--\r\n".encode(),
    ]
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def send(feedback: Feedback, url: str, user_agent: str) -> None:
    """Post *feedback* to the webhook. Raises OSError (urllib's errors
    included) when Discord can't be reached or refuses it."""
    payload = build_payload(feedback)
    if feedback.log_text:
        body, content_type = _multipart(payload, log_tail(feedback.log_text))
    else:
        body, content_type = json.dumps(payload).encode(), "application/json"
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": content_type, "User-Agent": user_agent},
    )
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_S) as resp:
        resp.read()
