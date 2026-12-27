"""Citizen's Watch's anonymous install proof, IP hashing and bans.

Every hash is an HMAC-SHA256 with a server-only secret, and fields are never
hashed together. No IP address is stored: rate limits use HMAC(daily key,
network), the daily key living in memory only and thrown away after a day;
bans keep HMAC(ban key, network) for banned networks alone.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Optional

# The puzzle: scrypt (memory-hard, so a GPU gains little) until a hash has
# DIFFICULTY_BITS leading zero bits. About 5 to 10 s of one CPU core.
SCRYPT_N = 2 ** 10
SCRYPT_R = 8
SCRYPT_P = 1
DIFFICULTY_BITS = 8
PUZZLE_LIFE_S = 120
TOKEN_LIFE_S = 24 * 3600
DAY_S = 24 * 3600


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64(text: str) -> bytes:
    text = str(text)
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def network_of(ip: str) -> str:
    """IPv4 as itself, IPv6 cut to its /64, so one home on IPv6 is one network."""
    try:
        address = ipaddress.ip_address(ip.strip())
    except ValueError:
        return "invalid"
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network(f"{address}/64", strict=False).network_address) + "/64"
    return str(address)


def mac(key: bytes, text: str) -> str:
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).hexdigest()


def solve_cost(seed: bytes, nonce: int) -> bytes:
    return hashlib.scrypt(nonce.to_bytes(8, "big"), salt=seed, n=SCRYPT_N, r=SCRYPT_R,
                          p=SCRYPT_P, dklen=32)


def leading_zero_bits(data: bytes) -> int:
    bits = 0
    for byte in data:
        if byte == 0:
            bits += 8
            continue
        return bits + (8 - byte.bit_length())
    return bits


def solve_puzzle(seed: bytes, bits: int, should_stop=lambda: False) -> Optional[int]:
    """The first nonce whose scrypt hash has *bits* leading zero bits (the
    app's side; here for the tests)."""
    nonce = 0
    while not should_stop():
        if leading_zero_bits(solve_cost(seed, nonce)) >= bits:
            return nonce
        nonce += 1
    return None


class DailyKey:
    """A random key that is replaced every day and never written down."""

    def __init__(self, clock=time.time):
        self._clock = clock
        self._lock = threading.Lock()
        self._day = None
        self._key = b""

    def get(self) -> bytes:
        day = int(self._clock() // DAY_S)
        with self._lock:
            if day != self._day:
                self._day, self._key = day, secrets.token_bytes(32)
            return self._key


@dataclass
class Secrets:
    """The server's secrets, one a use, from sealed environment variables."""
    puzzle_key: bytes
    token_key: bytes
    install_key: bytes
    ban_key: bytes

    @staticmethod
    def from_env(env) -> "Secrets":
        def key(name: str) -> bytes:
            value = env.get(name, "")
            if len(value) < 32:
                raise RuntimeError(f"{name} must be set to a random secret of 32+ characters")
            return value.encode("utf-8")
        return Secrets(key("CW_PUZZLE_KEY"), key("CW_TOKEN_KEY"), key("CW_INSTALL_KEY"),
                       key("CW_BAN_KEY"))

    @staticmethod
    def random() -> "Secrets":
        return Secrets(*(secrets.token_bytes(32) for _ in range(4)))


def _sign(key: bytes, body: dict) -> str:
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return b64(raw) + "." + b64(hmac.new(key, raw, hashlib.sha256).digest())


def _unsigned(key: bytes, text: str) -> Optional[dict]:
    try:
        raw_text, _, signature = str(text).partition(".")
        raw = unb64(raw_text)
        if not hmac.compare_digest(unb64(signature), hmac.new(key, raw, hashlib.sha256).digest()):
            return None
        body = json.loads(raw)
        return body if isinstance(body, dict) else None
    except (ValueError, TypeError):
        return None


class Identity:
    """Puzzles and install tokens. A puzzle is signed, lives two minutes and
    is bound to the network that asked, so none can be stockpiled or passed
    on; a token is 128 random bits, signed, and lives a day."""

    def __init__(self, keys: Secrets, daily: DailyKey, clock=time.time,
                 bits: int = DIFFICULTY_BITS):
        self.keys, self.daily, self.clock, self.bits = keys, daily, clock, bits

    def network_hash(self, ip: str) -> str:
        return mac(self.daily.get(), network_of(ip))

    def ban_hash(self, ip: str) -> str:
        return mac(self.keys.ban_key, network_of(ip))

    def puzzle(self, ip: str) -> dict:
        seed = secrets.token_bytes(16)
        body = {"seed": b64(seed), "bits": self.bits, "exp": int(self.clock()) + PUZZLE_LIFE_S,
                "net": self.network_hash(ip)}
        return {"puzzle": _sign(self.keys.puzzle_key, body), "seed": body["seed"],
                "bits": self.bits, "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P,
                "expires_in": PUZZLE_LIFE_S}

    def token_for(self, puzzle: str, nonce: int, ip: str) -> Optional[str]:
        body = _unsigned(self.keys.puzzle_key, puzzle)
        if body is None or int(body.get("exp", 0)) < self.clock():
            return None
        if not hmac.compare_digest(str(body.get("net", "")), self.network_hash(ip)):
            return None
        try:
            nonce = int(nonce)
            seed = unb64(body["seed"])
        except (ValueError, KeyError, TypeError):
            return None
        if not 0 <= nonce < 2 ** 63:
            return None
        if leading_zero_bits(solve_cost(seed, nonce)) < int(body.get("bits", self.bits)):
            return None
        return _sign(self.keys.token_key, {"id": b64(secrets.token_bytes(16)),
                                           "exp": int(self.clock()) + TOKEN_LIFE_S})

    def install_of(self, token: str) -> Optional[str]:
        """The install's hash for a good token, None for a bad or old one."""
        body = _unsigned(self.keys.token_key, token)
        if body is None or int(body.get("exp", 0)) < self.clock():
            return None
        return mac(self.keys.install_key, str(body.get("id", "")))


# Bans: only by hand (CGNAT, dorms and VPNs share addresses). Three strikes.
BAN_STEPS_S = (DAY_S, 7 * DAY_S, None)      # None: until lifted


def ban_until(strikes: int, now: float) -> Optional[float]:
    """When a network's ban ends after its *strikes*-th strike, None for never."""
    step = BAN_STEPS_S[min(max(strikes, 1), len(BAN_STEPS_S)) - 1]
    return None if step is None else now + step


class RateLimit:
    """At most *limit* hits a *window_s* per key, in memory only."""

    def __init__(self, limit: int, window_s: float, clock=time.time):
        self.limit, self.window_s, self.clock = limit, window_s, clock
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self.clock()
        with self._lock:
            if len(self._hits) > 100_000:
                since = now - self.window_s
                self._hits = {k: v for k, v in self._hits.items() if v and v[-1] > since}
            hits = [at for at in self._hits.get(key, []) if at > now - self.window_s]
            if len(hits) >= self.limit:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            return True
