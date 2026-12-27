"""Citizen's Watch's database: reports, bans and the server's own settings.

SQLAlchemy core, so the same code runs on SQLite (tests, a local try) and
Postgres (Railway). A report is kept 24 hours at most; nothing here names a
player, and the only network value a report row holds is a hash whose key
lives in memory for a day (``security.DailyKey``).
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import (Boolean, Column, Float, Integer, MetaData, String, Table, Text,
                        create_engine, delete, func, insert, select, update)
from sqlalchemy.engine import Engine

metadata = MetaData()

reports = Table(
    "reports", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("shard", String(64), nullable=False, index=True),
    Column("place", Text, nullable=False),          # JSON list, widest first
    Column("jurisdiction", String(80), nullable=False, default=""),
    Column("event", String(24), nullable=False),
    Column("attacker", String(8), nullable=False),
    Column("ship", String(80), nullable=False, default=""),
    Column("weight", Float, nullable=False),
    Column("at", Float, nullable=False, index=True),    # server time
    Column("window", Integer, nullable=False),           # at // 600
    Column("install", String(64), nullable=False, index=True),
    Column("net", String(64), nullable=False),
)

bans = Table(
    "bans", metadata,
    Column("ban_hash", String(64), primary_key=True),
    Column("strikes", Integer, nullable=False, default=0),
    Column("until", Float, nullable=True),          # None with banned: until lifted
    Column("banned", Boolean, nullable=False, default=False),
)

server_settings = Table(
    "server_settings", metadata,
    Column("name", String(40), primary_key=True),
    Column("value", Text, nullable=False),
)


def engine_for(url: str) -> Engine:
    if url.startswith("postgres://"):           # Railway's spelling
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    if url in ("sqlite://", "sqlite:///:memory:"):
        from sqlalchemy.pool import StaticPool
        kwargs["poolclass"] = StaticPool
    engine = create_engine(url, future=True, pool_pre_ping=True, **kwargs)
    metadata.create_all(engine)
    return engine


@dataclass(frozen=True)
class StoredReport:
    id: int
    shard: str
    place: tuple[str, ...]
    event: str
    attacker: str
    ship: str
    weight: float
    at: float
    install: str
    net: str


class Store:
    def __init__(self, engine: Engine, clock=time.time):
        self.engine, self.clock = engine, clock

    # -- reports ----------------------------------------------------------
    def add_report(self, *, shard, place, jurisdiction, event, attacker, ship, weight,
                   rank, install, net, window_s=600) -> tuple[bool, Optional[int]]:
        """Add a report, or raise the one this install already sent for the
        place in this window when the new event is heavier. (True, id) when
        stored, (False, None) when a lighter or equal one was there."""
        now = self.clock()
        window = int(now // window_s)
        place_text = json.dumps(list(place), ensure_ascii=False)
        with self.engine.begin() as db:
            old = db.execute(select(reports.c.id, reports.c.weight).where(
                reports.c.shard == shard, reports.c.place == place_text,
                reports.c.install == install, reports.c.window == window)).first()
            values = dict(jurisdiction=jurisdiction, event=event, attacker=attacker, ship=ship,
                          weight=weight, at=now, net=net)
            if old is not None:
                if weight <= old.weight:
                    return False, None
                db.execute(update(reports).where(reports.c.id == old.id).values(**values))
                return True, old.id
            result = db.execute(insert(reports).values(shard=shard, place=place_text,
                                                       window=window, install=install, **values))
            return True, int(result.inserted_primary_key[0])

    def reports_today(self, install: str) -> int:
        with self.engine.connect() as db:
            return int(db.execute(select(func.count()).select_from(reports).where(
                reports.c.install == install, reports.c.at > self.clock() - 86400)).scalar())

    def points_this_hour(self, install: str, shard: str, place) -> float:
        place_text = json.dumps(list(place), ensure_ascii=False)
        window = int(self.clock() // 600)
        with self.engine.connect() as db:
            return float(db.execute(select(func.coalesce(func.sum(reports.c.weight), 0.0)).where(
                reports.c.install == install, reports.c.shard == shard,
                reports.c.place == place_text, reports.c.at > self.clock() - 3600,
                reports.c.window != window)).scalar())

    def recent(self, shard: str, since_s: float = 86400) -> list[StoredReport]:
        with self.engine.connect() as db:
            rows = db.execute(select(reports).where(
                reports.c.shard == shard, reports.c.at > self.clock() - since_s)).all()
        return [StoredReport(r.id, r.shard, tuple(json.loads(r.place)), r.event, r.attacker,
                             r.ship, r.weight, r.at, r.install, r.net) for r in rows]

    def shards(self) -> list[str]:
        with self.engine.connect() as db:
            return [r[0] for r in db.execute(select(reports.c.shard).distinct().where(
                reports.c.at > self.clock() - 86400)).all()]

    def forget_old(self, keep_s: float = 86400) -> int:
        with self.engine.begin() as db:
            return db.execute(delete(reports).where(reports.c.at <= self.clock() - keep_s)).rowcount

    def wipe(self, *, shard: Optional[str] = None, place=None, hours: Optional[float] = None,
             report_ids=None) -> int:
        """Delete reports by shard, place (and every place under it), the
        last *hours* and/or ids. At least one must be given."""
        if shard is None and place is None and hours is None and not report_ids:
            raise ValueError("say what to wipe")
        query = delete(reports)
        if shard is not None:
            query = query.where(reports.c.shard == shard)
        if hours is not None:
            query = query.where(reports.c.at > self.clock() - float(hours) * 3600)
        if report_ids:
            query = query.where(reports.c.id.in_([int(i) for i in report_ids]))
        with self.engine.begin() as db:
            if place is None:
                return db.execute(query).rowcount
            prefix = json.dumps(list(place), ensure_ascii=False)[:-1]     # without its ]
            exact = prefix + "]"
            query = query.where((reports.c.place == exact) | reports.c.place.like(
                prefix.replace("%", r"\%").replace("_", r"\_") + ",%", escape="\\"))
            return db.execute(query).rowcount

    # -- bans --------------------------------------------------------------
    def is_banned(self, ban_hash: str) -> bool:
        with self.engine.connect() as db:
            row = db.execute(select(bans).where(bans.c.ban_hash == ban_hash)).first()
        if row is None or not row.banned:
            return False
        return row.until is None or row.until > self.clock()

    def strike(self, ban_hash: str, until_for) -> dict:
        """One more strike and the ban it brings (``until_for(strikes, now)``)."""
        now = self.clock()
        with self.engine.begin() as db:
            row = db.execute(select(bans).where(bans.c.ban_hash == ban_hash)).first()
            strikes = (row.strikes if row else 0) + 1
            until = until_for(strikes, now)
            values = dict(strikes=strikes, until=until, banned=True)
            if row is None:
                db.execute(insert(bans).values(ban_hash=ban_hash, **values))
            else:
                db.execute(update(bans).where(bans.c.ban_hash == ban_hash).values(**values))
        return {"strikes": strikes, "until": until}

    def lift(self, ban_hash: str) -> bool:
        with self.engine.begin() as db:
            return db.execute(update(bans).where(bans.c.ban_hash == ban_hash).values(
                banned=False, until=None)).rowcount > 0

    def clear_strikes(self, ban_hash: str) -> bool:
        with self.engine.begin() as db:
            return db.execute(delete(bans).where(bans.c.ban_hash == ban_hash)).rowcount > 0

    def list_bans(self) -> list[dict]:
        with self.engine.connect() as db:
            rows = db.execute(select(bans)).all()
        return [{"ban_hash": r.ban_hash, "strikes": r.strikes, "banned": bool(r.banned)
                 and (r.until is None or r.until > self.clock()), "until": r.until} for r in rows]

    # -- the server's own settings ----------------------------------------
    def setting(self, name: str, default=None):
        with self.engine.connect() as db:
            row = db.execute(select(server_settings.c.value).where(
                server_settings.c.name == name)).first()
        return default if row is None else json.loads(row[0])

    def set_setting(self, name: str, value) -> None:
        text = json.dumps(value)
        with self.engine.begin() as db:
            if db.execute(update(server_settings).where(server_settings.c.name == name).values(
                    value=text)).rowcount == 0:
                db.execute(insert(server_settings).values(name=name, value=text))
