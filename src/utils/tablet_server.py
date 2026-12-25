"""The tablet view's web server (#654): the overlay drawer's tabs as a web
page that a tablet or phone on the same network opens.

Qt-free. ``TabletServer`` serves the page's own files (handed in as bytes,
never read from disk by a request), the tabs' latest contents as JSON
(``publish``, from the GUI thread) and takes the taps and typing the page
sends back (``on_action``, called on the server's own thread: the caller
hands it on to the GUI thread).

It listens on every network interface of this PC, so any device on the same
network can open it, which the player chose over a secret link. Requests
from an address that is not private (a public one, where a PC sits straight
on the internet) are refused, and so is an action sent by a web page from
another site (its ``Origin`` names another host). It reads nothing from the
game and sends the game nothing.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Optional
from urllib.parse import parse_qs, urlsplit

logger = logging.getLogger(__name__)

# The port asked for first, and how many after it are tried when another
# program has it.
DEFAULT_PORT = 8765
PORT_TRIES = 10
# A device counts as watching while it asked for the tabs this recently, and
# a tab is wanted (worth building) while a device showing it asked this
# recently.
WATCHING_S = 5.0
# The largest action body read; a search box's text is far shorter.
MAX_ACTION_BYTES = 16 * 1024
# A press on a game control older than this is not taken any more. A tablet whose
# Wi-Fi was gone sends what it was given meanwhile once that is back, also when the
# page has long given up on it, and the ship is somewhere else by then.
LATE_S = 2.5
# What a refused request may still send before the connection closes.
DRAIN_BYTES, DRAIN_SECONDS = 1024 * 1024, 1.0
# How long a program that is closing stays for the pages still open, so that
# each hears it: a page asks every half second (tablet.js POLL_MS), and a
# tablet saving power on its Wi-Fi gets each answer a little late.
GOODBYE_S = 1.0

# The files the page is made of: served path -> content type.
PAGE_FILES = {
    "/": "text/html; charset=utf-8",
    "/tablet.js": "text/javascript; charset=utf-8",
    "/fit.js": "text/javascript; charset=utf-8",
    "/cockpit.js": "text/javascript; charset=utf-8",
    "/taps.js": "text/javascript; charset=utf-8",
    "/tablet.css": "text/css; charset=utf-8",
    "/cockpit.css": "text/css; charset=utf-8",
    "/manifest.webmanifest": "application/manifest+json; charset=utf-8",
    "/icon-192.png": "image/png",
    "/icon-512.png": "image/png",
}

Action = dict
# The page asks for a picture (a ship's top view, a maker's logo) at this
# path plus its name; ``TabletServer(images=)`` says which names it serves.
IMAGE_PATH = "/img/"
# How long a device may keep a picture: they change only with an update.
IMAGE_MAX_AGE_S = 24 * 60 * 60


def local_address() -> str:
    """This PC's address on its network, as other devices reach it.

    Asks which interface would carry a packet to a private address; nothing
    is sent (a UDP socket only picks its route on connect). 127.0.0.1 where
    there is no network."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def is_local_client(host: str) -> bool:
    """Whether a request from *host* comes from this PC's own network: a
    private, loopback or link-local address."""
    try:
        address = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    if getattr(address, "ipv4_mapped", None):
        address = address.ipv4_mapped
    return address.is_private or address.is_loopback or address.is_link_local


def same_origin(origin: Optional[str], host: Optional[str]) -> bool:
    """Whether an ``Origin`` header names the host the request went to (a
    request with none, as a plain page load sends, passes)."""
    if not origin:
        return True
    return bool(host) and urlsplit(origin).netloc.lower() == host.lower()


def named_by_address(host: Optional[str]) -> bool:
    """Whether a ``Host`` header names this PC by an address (or as
    localhost), as the address the Overlay tab shows does. A web site that
    points a name of its own at this PC (DNS rebinding) sends its name, so
    its page cannot read the tabs or send a tap."""
    if not host:
        return False
    name = urlsplit(f"//{host}").hostname or ""
    if name == "localhost":
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


class _Server(ThreadingHTTPServer):
    """An HTTP server that never shares its port.

    ``ThreadingHTTPServer`` sets ``SO_REUSEADDR``, which on Windows lets a
    second socket bind a port another one is listening on, so a busy port
    never moved on to the next one and two copies took the same port. On
    Windows the port is held with ``SO_EXCLUSIVEADDRUSE`` instead."""

    allow_reuse_address = sys.platform != "win32"

    def server_bind(self) -> None:
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if sys.platform == "win32" and exclusive is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        super().server_bind()


class TabletServer:
    """The tablet view's server. ``start`` it, ``publish`` each tab's
    contents and ``set_meta`` what the page needs around them (the tab list,
    colours, texts); ``stop`` it when the overlay stops."""

    def __init__(self, files: dict[str, bytes], on_action: Callable[[Action], None],
                 clock: Callable[[], float] = time.monotonic,
                 images: Optional[Callable[[str], Optional[tuple[bytes, str]]]] = None,
                 on_opened: Optional[Callable[[], None]] = None):
        self._files = {path: files[path] for path in PAGE_FILES}
        self._images = images
        self._on_opened = on_opened              # a device opened a tab: publish it now
        self._on_action = on_action
        self._clock = clock
        self._lock = threading.Lock()
        self._version = 0
        self._tabs: dict[str, str] = {}          # tab -> its JSON
        self._meta = "{}"
        self._meta_version = 0                   # the version it came with
        self._seen: dict[str, float] = {}         # client address -> last ask
        self._wanted: dict[str, float] = {}       # tab -> last asked for
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    # -- running -------------------------------------------------------------

    @property
    def port(self) -> Optional[int]:
        return self._httpd.server_address[1] if self._httpd is not None else None

    @property
    def running(self) -> bool:
        return self._httpd is not None

    def start(self, port: int = DEFAULT_PORT, host: str = "0.0.0.0",
              tries: int = PORT_TRIES) -> int:
        """Listen on *port*, or the next free one of *tries*; returns the
        port. Raises ``OSError`` when none is free. Port 0 takes any."""
        if self._httpd is not None:
            return self.port
        handler = _handler_for(self)
        error: Optional[OSError] = None
        for offset in range(max(1, tries) if port else 1):
            try:
                httpd = _Server((host, port + offset), handler)
                break
            except OSError as exc:
                error = exc
        else:
            raise error or OSError("no free port")
        httpd.daemon_threads = True
        self._httpd = httpd
        self._thread = threading.Thread(target=httpd.serve_forever, name="TabletServer",
                                        kwargs={"poll_interval": 0.25}, daemon=True)
        self._thread.start()
        logger.info(f"Tablet view: listening on port {self.port}")
        return self.port

    def stop(self) -> None:
        """Stop listening. A page still open is told at its next ask.

        Its connection outlives the port, and its thread goes on answering
        until the program ends, from here with 503 alone. Asking on a new
        connection gets no answer at all, not even a refusal: Windows'
        firewall drops what is sent to a port nobody listens on, and a
        browser waits 21 seconds or more for one."""
        httpd, self._httpd = self._httpd, None
        if httpd is None:
            return
        httpd.shutdown()
        httpd.server_close()
        if self._thread is not None:
            self._thread.join(2.0)
            self._thread = None
        if self.watching():
            # Not a daemon, so a program that is closing waits for it, with
            # its window already gone. Nothing else does.
            threading.Thread(target=time.sleep, args=(GOODBYE_S,), name="TabletGoodbye").start()
        with self._lock:
            self._seen.clear()
            self._wanted.clear()
            self._tabs.clear()
        logger.info("Tablet view: stopped")

    def address(self) -> str:
        """The address a tablet opens, "" while not running."""
        return f"http://{local_address()}:{self.port}" if self.running else ""

    # -- what the GUI thread hands it ----------------------------------------

    def publish(self, tab: str, content) -> bool:
        """Set *tab*'s contents (anything JSON takes); True when they changed."""
        text = json.dumps(content, separators=(",", ":"), ensure_ascii=False)
        with self._lock:
            if self._tabs.get(tab) == text:
                return False
            self._tabs[tab] = text
            self._version += 1
            return True

    def keep(self, tabs: set[str]) -> None:
        """Forget every tab but *tabs*: one no device shows, whose old contents
        would be the first thing a device sees that opens it again, and one a
        device may no longer have."""
        with self._lock:
            for gone in set(self._tabs) - tabs:
                del self._tabs[gone]

    def set_meta(self, meta) -> bool:
        """What the page shows around the tabs; True when it changed."""
        text = json.dumps(meta, separators=(",", ":"), ensure_ascii=False)
        with self._lock:
            if text == self._meta:
                return False
            self._meta = text
            self._version += 1
            self._meta_version = self._version
            return True

    def wanted_tabs(self) -> set[str]:
        """The tabs a device showed in the last ``WATCHING_S``."""
        now = self._clock()
        with self._lock:
            return {tab for tab, seen in self._wanted.items() if now - seen <= WATCHING_S}

    def watching(self) -> int:
        """How many devices asked for the tabs in the last ``WATCHING_S``."""
        now = self._clock()
        with self._lock:
            return sum(1 for seen in self._seen.values() if now - seen <= WATCHING_S)

    # -- what the server thread does -----------------------------------------

    def state(self, client: str, tabs: list[str], since: int) -> Optional[bytes]:
        """The page's poll: None when nothing changed since *since*. What is
        around the tabs comes with the first answer and whenever it changes,
        null otherwise: the cockpit asks for its readings many times a second."""
        now = self._clock()
        with self._lock:
            self._seen[client] = now
            opened = any(tab not in self._tabs and
                         now - self._wanted.get(tab, -WATCHING_S) >= WATCHING_S for tab in tabs)
            for tab in tabs:
                self._wanted[tab] = now
            if opened and self._on_opened is not None:
                self._on_opened()
            if since == self._version:
                return None
            parts = [f'"{tab}":{self._tabs[tab]}' for tab in tabs if tab in self._tabs]
            known = self._meta_version <= since < self._version
            body = (f'{{"version":{self._version},"meta":{"null" if known else self._meta},'
                    f'"tabs":{{{",".join(parts)}}}}}')
        return body.encode("utf-8")

    def page_file(self, path: str) -> Optional[tuple[bytes, str]]:
        if path in self._files:
            return self._files[path], PAGE_FILES[path]
        return None

    def image(self, name: str) -> Optional[tuple[bytes, str]]:
        """The picture *name* (after ``IMAGE_PATH``) and its type, or None:
        the ``images`` lookup decides which names exist."""
        if self._images is None:
            return None
        try:
            return self._images(name)
        except OSError:
            return None

    def late(self, action: Action) -> bool:
        """Whether *action* says it was made longer ago than ``LATE_S``. Its ``at``
        is this clock's own time in milliseconds: every answer has the time with
        it (``X-Now``), so the page knows how far its own clock is off."""
        at = action.get("at")
        return isinstance(at, (int, float)) and at < (self._clock() - LATE_S) * 1000

    def take_action(self, action: Action) -> None:
        try:
            self._on_action(action)
        except Exception:  # noqa: BLE001 - one bad tap must not stop the server
            logger.exception("Tablet view: an action failed")


def parse_action(body: bytes) -> Optional[Action]:
    """A posted action: ``{"tab": str, "path": str, "kind": str, ...}``, or
    None when it is not one."""
    try:
        action = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(action, dict):
        return None
    if not all(isinstance(action.get(key), str) for key in ("tab", "path", "kind")):
        return None
    return action


def _handler_for(server: TabletServer):
    class Handler(BaseHTTPRequestHandler):
        server_version = "SmartCitizenTablet"
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):  # noqa: A002 (the base class's name)
            logger.debug("Tablet view: " + format % args)

        def end_headers(self) -> None:
            self.send_header("X-Now", str(round(server._clock() * 1000)))
            super().end_headers()

        def _refuse(self, code: int) -> None:
            self.send_response(code)
            self.send_header("Content-Length", "0")
            if code >= 400:
                # A body left unread must not be taken for the next request.
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            if code >= 400:
                self._let_go()

        def _let_go(self) -> None:
            """Send the answer off, then drop what the device still sends.

            Closed with a body left unread, Windows resets the connection, and
            the device can lose the answer before it reads it. So the answer
            goes first and the rest is read and thrown away, a little at most
            and for a moment at most, never parsed."""
            try:
                self.wfile.flush()
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(DRAIN_SECONDS)
                left = DRAIN_BYTES
                while left > 0:
                    chunk = self.connection.recv(min(left, 65536))
                    if not chunk:
                        break
                    left -= len(chunk)
            except OSError:
                pass

        def _send(self, body: bytes, content_type: str, max_age: int = 0) -> None:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", f"max-age={max_age}" if max_age else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _allowed(self) -> bool:
            if not (is_local_client(self.client_address[0])
                    and named_by_address(self.headers.get("Host"))):
                self._refuse(403)
                return False
            return True

        def _stopped(self) -> bool:
            """Tell a page whose connection outlived ``stop()`` that the view
            has stopped. The connection stays open, so the page also hears at
            once when the view starts again."""
            if server.running:
                return False
            self.send_response(503)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return True

        def do_GET(self):  # noqa: N802 (the base class's name)
            if not self._allowed() or self._stopped():
                return
            url = urlsplit(self.path)
            if url.path == "/state":
                query = parse_qs(url.query)
                tabs = [tab for tab in query.get("tabs", [""])[0].split(",") if tab]
                try:
                    since = int(query.get("v", ["-1"])[0])
                except ValueError:
                    since = -1
                body = server.state(self.client_address[0], tabs, since)
                if body is None:
                    self._refuse(204)
                else:
                    self._send(body, "application/json; charset=utf-8")
                return
            if url.path.startswith(IMAGE_PATH):
                picture = server.image(url.path[len(IMAGE_PATH):])
                if picture is None:
                    self._refuse(404)
                else:
                    self._send(*picture, max_age=IMAGE_MAX_AGE_S)
                return
            page = server.page_file(url.path)
            if page is None:
                self._refuse(404)
            else:
                self._send(*page)

        def do_POST(self):  # noqa: N802 (the base class's name)
            if not self._allowed():
                return
            if urlsplit(self.path).path != "/action":
                self._refuse(404)
                return
            if not same_origin(self.headers.get("Origin"), self.headers.get("Host")):
                self._refuse(403)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if not 0 < length <= MAX_ACTION_BYTES:
                self._refuse(413 if length > MAX_ACTION_BYTES else 400)
                return
            action = parse_action(self.rfile.read(length))
            if self._stopped():        # its body is read, so the connection can stay
                return
            if action is None:
                self._refuse(400)
                return
            if server.late(action):
                logger.info(f"Tablet view: a press on {action['path'][:40]!r} came too late")
                self._refuse(409)      # a browser sends it all over again at a 408
                return
            server.take_action(action)
            self._refuse(204)

    return Handler
