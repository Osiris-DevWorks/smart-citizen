"""Linking Smart Citizen to a Battlestations account, and reading the mining
loadout a player saved there for a ship (5.0.0).

Linking is Battlestations' app link, a PKCE code flow through the browser:

1. :func:`new_link` makes a code verifier, its challenge and a state, and
   :class:`LinkListener` listens on a free port of 127.0.0.1.
2. The browser opens :func:`link_url`; the player signs in to Battlestations
   (with Discord) and presses Allow.
3. Battlestations sends the browser to ``http://127.0.0.1:<port>/callback``
   with a one-time code (5 minutes) and the state, or ``error=access_denied``.
4. :func:`redeem_code` trades the code and the verifier for a token
   (``bsat_...``) and the player's name. Only the verifier's holder can, so a
   code seen on the way is useless to anyone else.

The token never expires. It is sent as a bearer on GET and DELETE only, to
the API host only, and stops working when the player unlinks it in the app
(:func:`unlink`), on the website or with "sign out everywhere". Any 401 means
it is dead, so the caller forgets it (:class:`Unlinked`).

:func:`ship_readout` reads ``/sco/ships/{vehicle_id}`` (the telemetry class
name). With the token, a hull the player saved a loadout for comes back with
``source`` ``"loadout"``. :func:`mining_loadout` turns its mining block into
the Resolver's loadout (``mining_break``'s ``{"laser", "modules"}`` heads),
matching parts by their English name, because Battlestations names parts by
class name and English name and the Resolver by loc key.

:func:`protect` and :func:`unprotect` keep the token encrypted with the
Windows account (DPAPI), so a copied settings file or registry export does
not carry a usable token.

Qt-free. Locked by ``tests/test_battlestations.py``.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Optional

WEB_URL = "https://battlestations.osiris-devworks.com"
API_URL = "https://api-battlestations.osiris-devworks.com"
APP_NAME = "smart-citizen"
TOKEN_PREFIX = "bsat_"
# A link code lasts 5 minutes on the server, so waiting longer is pointless.
LINK_WAIT_S = 300
TIMEOUT_S = 15
LOADOUT_SOURCE = "loadout"

_VERIFIER_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
_STATE_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


class LinkError(Exception):
    """Linking did not finish: ``reason`` is ``denied`` (the player pressed
    Cancel), ``timeout``, ``expired`` (the code was refused) or ``network``."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(detail or reason)
        self.reason = reason


class Unlinked(Exception):
    """Battlestations refused the token (401): it was unlinked."""


@dataclass(frozen=True)
class Link:
    """One link attempt's secrets."""
    verifier: str
    challenge: str
    state: str


def _random(chars: str, length: int) -> str:
    return "".join(secrets.choice(chars) for _ in range(length))


def challenge_for(verifier: str) -> str:
    """The S256 PKCE challenge: base64url of SHA-256, without padding."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def new_link() -> Link:
    verifier = _random(_VERIFIER_CHARS, 64)
    return Link(verifier, challenge_for(verifier), _random(_STATE_CHARS, 32))


def link_url(port: int, link: Link) -> str:
    query = urllib.parse.urlencode({"app": APP_NAME, "port": port, "state": link.state,
                                    "challenge": link.challenge})
    return f"{WEB_URL}/app-link?{query}"


_PAGE = ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Smart Citizen</title>"
         "</head><body style='font-family:sans-serif;background:#0b131c;color:#d8e2ea;"
         "text-align:center;padding-top:80px'><h2>{title}</h2><p>{text}</p></body></html>")
PAGE_LINKED = ("Smart Citizen is linked",
               "You can close this tab and go back to Smart Citizen.")
PAGE_FAILED = ("Smart Citizen was not linked",
               "You can close this tab and try again from Smart Citizen.")


class LinkListener:
    """Waits on 127.0.0.1 for Battlestations to send the browser back with
    the code. Takes only ``/callback`` with the link's state; anything else
    is answered 404 and ignored."""

    def __init__(self, link: Link):
        self._link = link
        self._done = threading.Event()
        self.code = ""
        self.error = ""
        listener = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 (http.server's name)
                url = urllib.parse.urlsplit(self.path)
                query = urllib.parse.parse_qs(url.query)
                state = (query.get("state") or [""])[0]
                if url.path != "/callback" or not secrets.compare_digest(
                        state, listener._link.state):
                    self.send_error(404)
                    return
                listener.code = (query.get("code") or [""])[0]
                listener.error = (query.get("error") or [""])[0] or (
                    "" if listener.code else "denied")
                title, text = PAGE_LINKED if listener.code else PAGE_FAILED
                body = _PAGE.format(title=title, text=text).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                listener._done.set()

            def log_message(self, *_args):     # keep codes out of the log
                pass

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self._server.timeout = 0.5
        self.port = self._server.server_address[1]

    def wait(self, timeout: float = LINK_WAIT_S, stop: Optional[threading.Event] = None) -> str:
        """The code, once the browser comes back; raises :class:`LinkError`."""
        try:
            waited = 0.0
            while not self._done.is_set():
                if stop is not None and stop.is_set():
                    raise LinkError("cancelled")
                if waited >= timeout:
                    raise LinkError("timeout")
                self._server.handle_request()
                waited += self._server.timeout or 0.5
        finally:
            self._server.server_close()
        if not self.code:
            raise LinkError("denied", self.error)
        return self.code


def _request(method: str, path: str, token: str = "", body: Optional[dict] = None,
             timeout: float = TIMEOUT_S):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(API_URL + path, data=data, method=method)
    request.add_header("Accept", "application/json")
    request.add_header("User-Agent", "SmartCitizen")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    return urllib.request.urlopen(request, timeout=timeout)


def redeem_code(code: str, verifier: str) -> tuple:
    """Trade the browser's code for ``(token, player name)``."""
    try:
        with _request("POST", "/auth/app/token",
                      body={"code": code, "code_verifier": verifier}) as answer:
            data = json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise LinkError("expired" if error.code == 400 else "network", str(error)) from None
    except (OSError, ValueError) as error:
        raise LinkError("network", str(error)) from None
    token = data.get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token.startswith(TOKEN_PREFIX):
        raise LinkError("network", "no token in the answer")
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    name = user.get("display_name") or user.get("discord_username") or ""
    return token, str(name)


def unlink(token: str) -> None:
    """Ask Battlestations to forget the token. A token it no longer knows
    counts as unlinked too."""
    try:
        with _request("DELETE", "/auth/app/token", token=token):
            pass
    except urllib.error.HTTPError as error:
        if error.code != 401:
            raise


def ship_readout(vehicle_id: str, token: str = "") -> Optional[dict]:
    """Battlestations' answer for the hull *vehicle_id* (the telemetry class
    name), None for a hull it does not know. Raises :class:`Unlinked` on a
    401, OSError when it cannot be reached."""
    path = "/sco/ships/" + urllib.parse.quote(vehicle_id, safe="")
    try:
        with _request("GET", path, token=token) as answer:
            data = json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 401:
            raise Unlinked() from None
        if error.code == 404:
            return None
        raise
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _readout_of(answer: dict) -> dict:
    for key in ("readout", "scoReadout", "sco_readout"):
        value = answer.get(key)
        if isinstance(value, dict):
            return value
    return answer


def is_saved_loadout(answer: Optional[dict]) -> bool:
    """Whether the answer is the player's own saved loadout, not stock."""
    return isinstance(answer, dict) and answer.get("source") == LOADOUT_SOURCE


_PART_WORDS = re.compile(r"\b(mining|laser|module|gadget)\b")


def name_key(name: str) -> str:
    """A part's name, for matching: lower case, letters and digits only,
    without the words Mining, Laser, Module and Gadget."""
    text = _PART_WORDS.sub(" ", (name or "").casefold())
    return re.sub(r"[^0-9a-z]+", "", text)


def _by_english(table: dict) -> dict:
    found: dict = {}
    for part in table.values():
        key = name_key(getattr(part, "english", "") or part.name)
        if key:
            found.setdefault(key, part.key)
    return found


def mining_loadout(answer: Optional[dict], parts) -> Optional[list]:
    """The Resolver loadout in *answer*'s mining block: one
    ``{"laser": key, "modules": [key or ""]}`` a head, in port order, with
    ``"crafted"`` (:func:`crafted_bonus`) on a crafted laser, or None when it
    has no saved loadout, no mining block or no laser SCO knows.
    *parts* is ``mining_break.MiningParts``."""
    if answer is None or not is_saved_loadout(answer):
        return None
    mining = _readout_of(answer).get("mining")
    heads = mining.get("heads") if isinstance(mining, dict) else None
    if not isinstance(heads, list) or not heads:
        return None
    lasers, modules = _by_english(parts.lasers), _by_english(parts.modules)
    loadout = []
    for head in heads:
        head = head if isinstance(head, dict) else {}
        laser = lasers.get(name_key(head.get("name") or ""), "")
        fitted = []
        for module in head.get("modules") or []:
            name = module.get("name") if isinstance(module, dict) else ""
            fitted.append(modules.get(name_key(name or ""), "") if name else "")
        fitted_head = {"laser": laser, "modules": fitted}
        bonus = crafted_bonus(head)
        if laser and bonus != 1.0:
            fitted_head["crafted"] = bonus
        loadout.append(fitted_head)
    if not any(head["laser"] for head in loadout):
        return None
    return loadout


def _top_power(value) -> float:
    top = value.get("max") if isinstance(value, dict) else None
    return float(top) if isinstance(top, (int, float)) and top > 0 else 0.0


def crafted_bonus(head: dict) -> float:
    """What a crafted laser's slot qualities do to its power: Battlestations'
    crafted power over its stock power, 1.0 for a laser not crafted or an
    answer without both. Battlestations' powers come from the wiki, which can
    be a patch behind, so the Resolver takes only this ratio and keeps the
    power the game's own text gives."""
    if not isinstance(head, dict) or head.get("quality") is None:
        return 1.0
    crafted, stock = _top_power(head.get("power")), _top_power(head.get("stock_power"))
    return crafted / stock if crafted and stock else 1.0


# -- the Ship tab's Loadout group (5.0.0) ----------------------------------

GUN = "gun"
MISSILE = "missile"


@dataclass(frozen=True)
class WeaponLine:
    """Weapons of one name on the loadout: how many, their size and kind
    (:data:`GUN` or :data:`MISSILE`), one's alpha, its magazine and its
    range in metres (a gun's reach, a missile's lock range)."""
    count: int
    size: Optional[int]
    kind: str
    name: str
    alpha: Optional[float]
    ammo: Optional[int]
    range: Optional[float] = None


@dataclass(frozen=True)
class ShipLoadout:
    """What the Ship tab shows from Battlestations' answer for a hull: the
    player's saved loadout (``saved``, with its name) or the stock fit.
    Each figure is None where the answer has none."""
    saved: bool
    name: str
    slug: str
    guns: int
    gun_dps: Optional[float]
    gun_alpha: Optional[float]
    missiles: int
    missile_salvo: Optional[float]
    shield_hp: Optional[float]
    shield_regen: Optional[float]
    hull_hp: Optional[float]
    armor_hp: Optional[float]
    scm: Optional[float]
    nav: Optional[float]
    weapons: tuple = ()

    def build_url(self) -> str:
        """Battlestations' Crucible on this hull, to save a loadout there."""
        if not self.slug:
            return WEB_URL
        return f"{WEB_URL}/crucible/ship/{urllib.parse.quote(self.slug, safe='')}"


def _figure(value) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) \
        and value >= 0 else None


def _count(value) -> int:
    return int(value) if isinstance(value, (int, float)) and value > 0 else 0


def _part(block, key) -> Optional[float]:
    return _figure(block.get(key)) if isinstance(block, dict) else None


def _weapon_lines(weapons) -> tuple:
    """The loadout's weapons, one line per kind, size and name, guns first,
    then the biggest; the readout lists one entry per weapon."""
    counts: dict = {}
    facts: dict = {}
    for weapon in weapons if isinstance(weapons, list) else []:
        if not isinstance(weapon, dict) or not weapon.get("name"):
            continue
        kind = MISSILE if weapon.get("kind") == MISSILE else GUN
        size = weapon.get("size") if isinstance(weapon.get("size"), int) else None
        key = (kind, size, str(weapon["name"]))
        counts[key] = counts.get(key, 0) + 1
        facts.setdefault(key, (_figure(weapon.get("alpha")), _count(weapon.get("ammo")) or None,
                               _figure(weapon.get("range")) or None))
    lines = [WeaponLine(count, size, kind, name, *facts[kind, size, name])
             for (kind, size, name), count in counts.items()]
    lines.sort(key=lambda line: (line.kind != GUN, -(line.size or 0), line.name))
    return tuple(lines)


def ship_loadout(answer: Optional[dict]) -> Optional[ShipLoadout]:
    """The Ship tab's loadout in *answer* (:func:`ship_readout`), or None
    when it carries no readout."""
    if not isinstance(answer, dict):
        return None
    readout = _readout_of(answer)
    if "guns" not in readout and "weapons" not in readout:
        return None
    guns, ordnance = readout.get("guns"), readout.get("ordnance")
    shield, armor = readout.get("shield"), readout.get("armor")
    speeds = readout.get("performance")
    saved = is_saved_loadout(answer)
    return ShipLoadout(
        saved=saved,
        name=str(answer.get("loadout_name") or "") if saved else "",
        slug=str(answer.get("slug") or ""),
        guns=_count(guns.get("count")) if isinstance(guns, dict) else 0,
        gun_dps=_part(guns, "dps"),
        gun_alpha=_part(guns, "alpha"),
        missiles=_count(ordnance.get("count")) if isinstance(ordnance, dict) else 0,
        missile_salvo=_part(ordnance, "max_salvo"),
        shield_hp=_part(shield, "hp") or None,
        shield_regen=_part(shield, "regen"),
        hull_hp=_part(armor, "hull_hp"),
        armor_hp=_part(armor, "armor_hp"),
        scm=_part(speeds, "scm") or None,
        nav=_part(speeds, "nav") or None,
        weapons=_weapon_lines(readout.get("weapons")),
    )


def gun_range(loadout: ShipLoadout) -> Optional[float]:
    """The shortest gun range on *loadout*, in metres: inside it every gun
    reaches. None when no gun carries a range (an older readout)."""
    ranges = [line.range for line in loadout.weapons if line.kind == GUN and line.range]
    return min(ranges) if ranges else None


# -- keeping the token -----------------------------------------------------

_PROTECTED = "dpapi:"


def protect(token: str) -> str:
    """The token as stored: encrypted for this Windows account (DPAPI), or
    as it is where DPAPI is not there (tests on Linux)."""
    if not token:
        return ""
    blob = _dpapi(token.encode("utf-8"), encrypt=True)
    if blob is None:
        return token
    return _PROTECTED + base64.b64encode(blob).decode("ascii")


def unprotect(stored: str) -> str:
    """The token :func:`protect` stored, "" when it cannot be read (another
    Windows account or PC: link again)."""
    if not stored:
        return ""
    if not stored.startswith(_PROTECTED):
        return stored if stored.startswith(TOKEN_PREFIX) else ""
    try:
        blob = base64.b64decode(stored[len(_PROTECTED):])
    except ValueError:
        return ""
    plain = _dpapi(blob, encrypt=False)
    return plain.decode("utf-8", "replace") if plain else ""


def _dpapi(data: bytes, encrypt: bool) -> Optional[bytes]:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    blob_out = Blob()
    crypt32 = ctypes.windll.crypt32      # type: ignore[attr-defined]
    call = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    ok = call(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out))
    if not ok:
        return None
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)   # type: ignore[attr-defined]
