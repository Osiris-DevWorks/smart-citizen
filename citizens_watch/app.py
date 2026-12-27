"""Citizen's Watch's web service (FastAPI).

    GET  /v1/puzzle           a proof-of-work puzzle for an install token
    POST /v1/token            {"puzzle", "nonce"} -> {"token"} (a day)
    POST /v1/report           one hit or death report, with the token
    GET  /v1/map/{shard}      the shard's places and their reports (10 s cache)
    GET  /healthz
    /v1/admin/...             with X-Admin-Key: pause, wipe, ban, lift,
                              clear strikes, list bans, list reports, severity

Run: ``uvicorn citizens_watch.app:app`` from the repo root, with the
variables README.md lists. Nothing here deploys anything.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import threading
import time
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from citizens_watch import security
from citizens_watch.store import Store, engine_for
from src.utils import danger_score as ds

MAX_BODY_BYTES = 2048
MAP_CACHE_S = 10
REPORT_WINDOW_S = 600
REPORTS_A_DAY = 20
POINTS_AN_HOUR = 2.0
CLOCK_SLACK_S = 15 * 60
MAX_PLACES = 500
MAX_REPORTS_A_PLACE = 200

SHARD_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
SHIP_RE = re.compile(r"^[A-Za-z0-9_]{0,80}$")
# A place name: letters of any script, digits, spaces and a little punctuation.
NAME_RE = re.compile(r"^[\w][\w \-'.()&/:]{0,63}$", re.UNICODE)
JURISDICTION_RE = re.compile(r"^[\w \-'.()&/:]{0,80}$", re.UNICODE)


class Config:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.admin_key = env.get("CW_ADMIN_KEY", "")
        self.origin_secret = env.get("CW_ORIGIN_SECRET", "")
        self.database_url = env.get("DATABASE_URL", "sqlite:///citizens_watch.db")


def _client_ip(request: Request, config: Config) -> str:
    if config.origin_secret:
        forwarded = request.headers.get("cf-connecting-ip", "")
        if forwarded:
            return forwarded
    return request.client.host if request.client else "0.0.0.0"


def _place(value) -> tuple[str, ...]:
    if not isinstance(value, list) or not 1 <= len(value) <= 6:
        raise HTTPException(422, "place")
    names = []
    for name in value:
        if not isinstance(name, str) or not NAME_RE.match(name.strip()):
            raise HTTPException(422, "place")
        names.append(name.strip())
    return tuple(names)


def create_app(store: Store, identity: security.Identity, config: Config,
               clock=time.time) -> FastAPI:
    app = FastAPI(title="Citizen's Watch", docs_url=None, redoc_url=None, openapi_url=None)
    limits = {
        "puzzle": security.RateLimit(30, 3600, clock),
        "token": security.RateLimit(10, 86400, clock),
        "report": security.RateLimit(60, 3600, clock),
        "map": security.RateLimit(1200, 3600, clock),
    }
    map_cache: dict[str, tuple[float, dict]] = {}
    # Which network sent a report, by id, for "ban whoever sent report N".
    # Memory only, gone after a day or a restart, as the reports are.
    senders: dict[int, tuple[str, float]] = {}
    lock = threading.Lock()

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.url.path != "/healthz" and config.origin_secret and not hmac.compare_digest(
                request.headers.get("x-origin-secret", ""), config.origin_secret):
            return JSONResponse({"error": "forbidden"}, status_code=403)
        length = request.headers.get("content-length")
        if length is not None and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
            return JSONResponse({"error": "too large"}, status_code=413)
        return await call_next(request)

    def network(request: Request, limit: str) -> tuple[str, str]:
        ip = _client_ip(request, config)
        if store.is_banned(identity.ban_hash(ip)):
            raise HTTPException(403, "banned")
        net = identity.network_hash(ip)
        if not limits[limit].allow(net):
            raise HTTPException(429, "slow down")
        return ip, net

    async def body(request: Request) -> dict:
        raw = await request.body()
        if len(raw) > MAX_BODY_BYTES:
            raise HTTPException(413, "too large")
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            raise HTTPException(400, "json")
        if not isinstance(data, dict):
            raise HTTPException(400, "json")
        return data

    def paused() -> bool:
        return bool(store.setting("paused", False))

    def auto_severity() -> ds.Severity:
        values = store.setting("severity", None) or {}
        try:
            return ds.Severity(**{k: float(v) for k, v in values.items()
                                  if k in ds.Severity.__dataclass_fields__}).clamped()
        except (TypeError, ValueError):
            return ds.DEFAULT_SEVERITY

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/v1/puzzle")
    def puzzle(request: Request):
        ip, _net = network(request, "puzzle")
        return identity.puzzle(ip)

    @app.post("/v1/token")
    async def token(request: Request):
        ip, _net = network(request, "token")
        data = await body(request)
        issued = identity.token_for(data.get("puzzle", ""), data.get("nonce", -1), ip)
        if issued is None:
            raise HTTPException(400, "puzzle")
        return {"token": issued, "expires_in": security.TOKEN_LIFE_S}

    @app.post("/v1/report")
    async def report(request: Request):
        if paused():
            return JSONResponse({"paused": True}, status_code=503)
        ip, net = network(request, "report")
        data = await body(request)
        install = identity.install_of(str(data.get("install", "")))
        if install is None:
            raise HTTPException(401, "token")
        shard = data.get("shard")
        if not isinstance(shard, str) or not SHARD_RE.match(shard):
            raise HTTPException(422, "shard")
        event, attacker = data.get("event"), data.get("attacker")
        if event not in ds.EVENTS or attacker not in ds.ATTACKERS:
            raise HTTPException(422, "event")
        ship = data.get("ship", "") or ""
        jurisdiction = (data.get("jurisdiction", "") or "")
        if not isinstance(ship, str) or not SHIP_RE.match(ship):
            raise HTTPException(422, "ship")
        if not isinstance(jurisdiction, str) or not JURISDICTION_RE.match(jurisdiction):
            raise HTTPException(422, "jurisdiction")
        place = _place(data.get("place"))
        sent_at = data.get("time")
        if not isinstance(sent_at, (int, float)) or abs(float(sent_at) - clock()) > CLOCK_SLACK_S:
            raise HTTPException(422, "time")
        if store.reports_today(install) >= REPORTS_A_DAY:
            raise HTTPException(429, "day")
        weight = ds.weight(event, attacker)
        room = POINTS_AN_HOUR - store.points_this_hour(install, shard, place)
        if room <= 0:
            return {"stored": False}
        stored, report_id = store.add_report(
            shard=shard, place=place, jurisdiction=jurisdiction.strip(), event=event,
            attacker=attacker, ship=ship, weight=min(weight, room), rank=ds.EVENT_RANK[event],
            install=install, net=net, window_s=REPORT_WINDOW_S)
        if stored and report_id is not None:
            with lock:
                senders[report_id] = (identity.ban_hash(ip), clock())
        return {"stored": stored}

    def build_map(shard: str) -> dict:
        now = clock()
        out = {"v": 1, "shard": shard, "built": int(now), "paused": paused(),
               "severity": auto_severity().__dict__, "places": []}
        if out["paused"]:
            return out
        by_place: dict[tuple, list] = {}
        for item in store.recent(shard, ds.KEEP_MIN * 60):
            by_place.setdefault(item.place, []).append(item)
        places = []
        for place, items in by_place.items():
            items.sort(key=lambda r: -r.at)
            total = sum(r.weight for r in items)
            heaviest_net = max((sum(r.weight for r in items if r.net == n)
                                for n in {r.net for r in items}), default=0.0)
            places.append({
                "place": list(place),
                "r": [[round((now - r.at) / 60, 1), r.weight, r.event, r.attacker, r.ship]
                      for r in items[:MAX_REPORTS_A_PLACE]],
                "unconfirmed": total >= ds.DEFAULT_SEVERITY.medium_at and heaviest_net > total / 2,
            })
        places.sort(key=lambda p: p["r"][0][0])
        out["places"] = places[:MAX_PLACES]
        return out

    @app.get("/v1/map/{shard}")
    def map_for(shard: str, request: Request):
        if not SHARD_RE.match(shard):
            raise HTTPException(422, "shard")
        network(request, "map")
        with lock:
            cached = map_cache.get(shard)
        if cached is None or clock() - cached[0] >= MAP_CACHE_S:
            cached = (clock(), build_map(shard))
            with lock:
                map_cache[shard] = cached
                for report_id in [i for i, (_h, at) in senders.items() if at < clock() - 86400]:
                    del senders[report_id]
            store.forget_old(ds.KEEP_MIN * 60)
        return JSONResponse(cached[1], headers={"Cache-Control": f"public, max-age={MAP_CACHE_S}"})

    # -- admin ---------------------------------------------------------------
    def admin(key: Optional[str]) -> None:
        if not config.admin_key or len(config.admin_key) < 32 or not hmac.compare_digest(
                key or "", config.admin_key):
            raise HTTPException(404, "not found")

    def drop_cache():
        with lock:
            map_cache.clear()

    @app.post("/v1/admin/pause")
    async def admin_pause(request: Request, x_admin_key: Optional[str] = Header(None)):
        admin(x_admin_key)
        data = await body(request)
        store.set_setting("paused", bool(data.get("paused", True)))
        drop_cache()
        return {"paused": paused()}

    @app.post("/v1/admin/severity")
    async def admin_severity(request: Request, x_admin_key: Optional[str] = Header(None)):
        admin(x_admin_key)
        data = await body(request)
        try:
            chosen = ds.Severity(**{k: float(v) for k, v in data.items()
                                    if k in ds.Severity.__dataclass_fields__}).clamped()
        except (TypeError, ValueError):
            raise HTTPException(422, "severity")
        store.set_setting("severity", chosen.__dict__)
        drop_cache()
        return chosen.__dict__

    @app.post("/v1/admin/wipe")
    async def admin_wipe(request: Request, x_admin_key: Optional[str] = Header(None)):
        admin(x_admin_key)
        data = await body(request)
        place = _place(data["place"]) if data.get("place") is not None else None
        try:
            removed = store.wipe(shard=data.get("shard"), place=place, hours=data.get("hours"),
                                 report_ids=data.get("ids"))
        except ValueError as error:
            raise HTTPException(422, str(error))
        drop_cache()
        return {"removed": removed}

    @app.get("/v1/admin/reports/{shard}")
    def admin_reports(shard: str, x_admin_key: Optional[str] = Header(None)):
        admin(x_admin_key)
        now = clock()
        return [{"id": r.id, "place": list(r.place), "event": r.event, "attacker": r.attacker,
                 "minutes_ago": round((now - r.at) / 60, 1), "install": r.install[:8],
                 "net": r.net[:8]} for r in store.recent(shard)]

    def ban_hash_of(data: dict) -> str:
        if data.get("ban_hash"):
            return str(data["ban_hash"])
        if data.get("ip"):
            return identity.ban_hash(str(data["ip"]))
        if data.get("report") is not None:
            with lock:
                found = senders.get(int(data["report"]))
            if found:
                return found[0]
        raise HTTPException(404, "no such report or address")

    @app.post("/v1/admin/ban")
    async def admin_ban(request: Request, x_admin_key: Optional[str] = Header(None)):
        admin(x_admin_key)
        target = ban_hash_of(await body(request))
        return {"ban_hash": target, **store.strike(target, security.ban_until)}

    @app.post("/v1/admin/lift")
    async def admin_lift(request: Request, x_admin_key: Optional[str] = Header(None)):
        admin(x_admin_key)
        return {"lifted": store.lift(ban_hash_of(await body(request)))}

    @app.post("/v1/admin/clear-strikes")
    async def admin_clear(request: Request, x_admin_key: Optional[str] = Header(None)):
        admin(x_admin_key)
        return {"cleared": store.clear_strikes(ban_hash_of(await body(request)))}

    @app.get("/v1/admin/bans")
    def admin_bans(x_admin_key: Optional[str] = Header(None)):
        admin(x_admin_key)
        return store.list_bans()

    return app


def _from_env() -> FastAPI:
    config = Config()
    keys = security.Secrets.from_env(os.environ)
    return create_app(Store(engine_for(config.database_url)),
                      security.Identity(keys, security.DailyKey()), config)


app = _from_env() if os.environ.get("CW_PUZZLE_KEY") else None
