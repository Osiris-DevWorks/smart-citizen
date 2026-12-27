"""Citizen's Watch server: scoring, install proof, limits, map and admin."""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from citizens_watch import security  # noqa: E402
from citizens_watch.app import Config, create_app  # noqa: E402
from citizens_watch.store import Store, engine_for  # noqa: E402
from src.utils import danger_score as ds  # noqa: E402

ADMIN = "a" * 40


class Clock:
    def __init__(self, now=1_800_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def world():
    clock = Clock()
    store = Store(engine_for("sqlite://"), clock)
    identity = make_identity(clock, 2)
    config = Config({"CW_ADMIN_KEY": ADMIN})
    client = TestClient(create_app(store, identity, config, clock))
    return clock, store, identity, client


def make_identity(clock, bits):
    return security.Identity(security.Secrets.random(), security.DailyKey(clock), clock, bits=bits)


def token(client):
    puzzle = client.get("/v1/puzzle").json()
    nonce = security.solve_puzzle(security.unb64(puzzle["seed"]), puzzle["bits"])
    answer = client.post("/v1/token", json={"puzzle": puzzle["puzzle"], "nonce": nonce})
    assert answer.status_code == 200
    return answer.json()["token"]


def report(client, clock, install, **over):
    body = {"install": install, "shard": "pub_euw1b_1", "place": ["Stanton", "Hurston", "Lorville"],
            "jurisdiction": "Hurston Dynamics", "event": "death", "attacker": "player",
            "ship": "AEGS_Gladius", "time": clock.now}
    body.update(over)
    return client.post("/v1/report", json=body)


class TestScore:
    def test_weights(self):
        assert ds.weight(ds.EVENT_DEATH, ds.ATTACKER_PLAYER) == 2
        assert ds.weight(ds.EVENT_DEATH, ds.ATTACKER_NPC) == 1
        assert ds.weight(ds.EVENT_HULL_HIT, ds.ATTACKER_PLAYER) == 0.5

    def test_fades_linearly_and_never_below_zero(self):
        assert ds.score([(0, 2.0)]) == 2.0
        assert ds.score([(10, 2.0)]) == pytest.approx(1.0)
        assert ds.score([(30, 2.0)]) == 0.0
        # The first fades to 0 before the second arrives: no debt carried.
        assert ds.score([(60, 1.0), (0, 1.0)]) == pytest.approx(1.0)

    def test_levels(self):
        assert ds.level([]) == ds.LEVEL_QUIET
        assert ds.level([(31, 9.0)]) == ds.LEVEL_QUIET
        assert ds.level([(0, 0.5)]) == ds.LEVEL_LOW
        assert ds.level([(0, 2.0)]) == ds.LEVEL_MEDIUM
        assert ds.level([(0, 2.0), (0, 2.0)]) == ds.LEVEL_HIGH
        # Within the quiet window but faded to 0 still shows Low.
        assert ds.level([(25, 2.0)]) == ds.LEVEL_LOW

    def test_level_at_least(self):
        assert ds.level_at_least(ds.LEVEL_HIGH, ds.LEVEL_MEDIUM)
        assert not ds.level_at_least(ds.LEVEL_LOW, ds.LEVEL_MEDIUM)
        assert not ds.level_at_least("nonsense", ds.LEVEL_LOW)

    def test_custom_values_are_clamped(self):
        wild = ds.Severity(fade=-5, medium_at=500, high_at=1, quiet_after_min=0).clamped()
        assert wild.fade == 0.01 and wild.medium_at == 50 and wild.high_at == 50
        assert wild.quiet_after_min == 1


class TestSecurity:
    def test_networks(self):
        assert security.network_of("1.2.3.4") == "1.2.3.4"
        assert security.network_of("2001:db8:1:2:3:4:5:6") == security.network_of("2001:db8:1:2::9")
        assert security.network_of("::ffff:1.2.3.4") == "1.2.3.4"
        assert security.network_of("bogus") == "invalid"

    def test_puzzle_is_bound_to_its_network_and_expires(self):
        clock = Clock()
        identity = make_identity(clock, 2)
        puzzle = identity.puzzle("1.2.3.4")
        nonce = security.solve_puzzle(security.unb64(puzzle["seed"]), 2)
        assert identity.token_for(puzzle["puzzle"], nonce, "5.6.7.8") is None
        clock.now += security.PUZZLE_LIFE_S + 1
        assert identity.token_for(puzzle["puzzle"], nonce, "1.2.3.4") is None

    def test_wrong_nonce_and_forged_puzzle_fail(self):
        clock = Clock()
        identity = make_identity(clock, 12)
        puzzle = identity.puzzle("1.2.3.4")
        seed = security.unb64(puzzle["seed"])
        bad = next(n for n in range(100)
                   if security.leading_zero_bits(security.solve_cost(seed, n)) < 12)
        assert identity.token_for(puzzle["puzzle"], bad, "1.2.3.4") is None
        assert identity.token_for(puzzle["puzzle"] + "x", 0, "1.2.3.4") is None

    def test_token_lives_a_day(self):
        clock = Clock()
        identity = make_identity(clock, 1)
        puzzle = identity.puzzle("1.2.3.4")
        nonce = security.solve_puzzle(security.unb64(puzzle["seed"]), 1)
        issued = identity.token_for(puzzle["puzzle"], nonce, "1.2.3.4")
        assert identity.install_of(issued)
        clock.now += security.TOKEN_LIFE_S + 1
        assert identity.install_of(issued) is None

    def test_ban_steps(self):
        assert security.ban_until(1, 0) == security.DAY_S
        assert security.ban_until(2, 0) == 7 * security.DAY_S
        assert security.ban_until(3, 0) is None
        assert security.ban_until(9, 0) is None

    def test_secrets_must_be_long(self):
        with pytest.raises(RuntimeError):
            security.Secrets.from_env({"CW_PUZZLE_KEY": "short"})


class TestReports:
    def test_a_report_reaches_the_map(self, world):
        clock, _store, _identity, client = world
        assert report(client, clock, token(client)).json() == {"stored": True}
        body = client.get("/v1/map/pub_euw1b_1").json()
        assert body["places"][0]["place"] == ["Stanton", "Hurston", "Lorville"]
        assert body["places"][0]["r"][0][:2] == [0.0, 2.0]
        assert "install" not in str(body) and "net" not in body["places"][0]

    def test_bad_token_and_bad_fields(self, world):
        clock, _s, _i, client = world
        assert report(client, clock, "nope").status_code == 401
        install = token(client)
        assert report(client, clock, install, event="kill").status_code == 422
        assert report(client, clock, install, attacker="Bob").status_code == 422
        assert report(client, clock, install, place=[]).status_code == 422
        assert report(client, clock, install, place=["<script>"]).status_code == 422
        assert report(client, clock, install, shard="../x").status_code == 422
        assert report(client, clock, install, time=clock.now - 3600).status_code == 422
        assert report(client, clock, install, time=clock.now + 3600).status_code == 422

    def test_one_report_a_window_heaviest_wins(self, world):
        clock, store, _i, client = world
        install = token(client)
        report(client, clock, install, event="hull_hit")
        assert report(client, clock, install, event="hull_hit").json() == {"stored": False}
        assert report(client, clock, install, event="death").json() == {"stored": True}
        assert [r.event for r in store.recent("pub_euw1b_1")] == ["death"]

    def test_two_points_a_place_an_hour(self, world):
        clock, store, _i, client = world
        install = token(client)
        report(client, clock, install)
        clock.now += 601
        assert report(client, clock, install, time=clock.now).json() == {"stored": False}
        clock.now += 3600
        assert report(client, clock, install, time=clock.now).json() == {"stored": True}

    def test_twenty_a_day(self, world):
        clock, _s, _i, client = world
        install = token(client)
        for n in range(20):
            answer = report(client, clock, install, place=["Stanton", f"Place {n}"])
            assert answer.status_code == 200
        assert report(client, clock, install, place=["Stanton", "Place 99"]).status_code == 429

    def test_old_reports_are_forgotten(self, world):
        clock, store, _i, client = world
        report(client, clock, token(client))
        clock.now += 86400 + 60
        client.get("/v1/map/pub_euw1b_1")
        assert store.recent("pub_euw1b_1", 10 ** 9) == []

    def test_map_is_cached_ten_seconds(self, world):
        clock, _s, _i, client = world
        install = token(client)
        assert client.get("/v1/map/pub_euw1b_1").json()["places"] == []
        report(client, clock, install)
        assert client.get("/v1/map/pub_euw1b_1").json()["places"] == []
        clock.now += 10
        assert len(client.get("/v1/map/pub_euw1b_1").json()["places"]) == 1

    def test_one_network_alone_is_unconfirmed(self, world):
        clock, _s, _i, client = world
        report(client, clock, token(client))
        report(client, clock, token(client))
        place = client.get("/v1/map/pub_euw1b_1").json()["places"][0]
        assert place["unconfirmed"] is True

    def test_body_size_cap(self, world):
        _c, _s, _i, client = world
        answer = client.post("/v1/report", content=b"x" * 5000,
                             headers={"content-type": "application/json"})
        assert answer.status_code == 413


class TestAdmin:
    def test_admin_needs_the_key(self, world):
        _c, _s, _i, client = world
        assert client.get("/v1/admin/bans").status_code == 404
        assert client.get("/v1/admin/bans", headers={"x-admin-key": "x" * 40}).status_code == 404
        assert client.get("/v1/admin/bans", headers={"x-admin-key": ADMIN}).json() == []

    def test_pause_stops_reports_and_empties_the_map(self, world):
        clock, _s, _i, client = world
        install = token(client)
        report(client, clock, install)
        client.post("/v1/admin/pause", json={"paused": True}, headers={"x-admin-key": ADMIN})
        assert report(client, clock, install).status_code == 503
        body = client.get("/v1/map/pub_euw1b_1").json()
        assert body["paused"] is True and body["places"] == []

    def test_wipe_a_place_and_what_is_under_it(self, world):
        clock, store, _i, client = world
        install = token(client)
        report(client, clock, install, place=["Stanton", "Hurston"])
        report(client, clock, install, place=["Stanton", "Hurston", "Lorville"])
        report(client, clock, install, place=["Stanton", "Hurston_X"])
        removed = client.post("/v1/admin/wipe", json={"place": ["Stanton", "Hurston"]},
                              headers={"x-admin-key": ADMIN}).json()
        assert removed == {"removed": 2}
        assert [r.place for r in store.recent("pub_euw1b_1")] == [("Stanton", "Hurston_X")]

    def test_ban_by_report_then_lift(self, world):
        clock, _s, _i, client = world
        install = token(client)
        report(client, clock, install)
        report_id = client.get("/v1/admin/reports/pub_euw1b_1",
                               headers={"x-admin-key": ADMIN}).json()[0]["id"]
        ban = client.post("/v1/admin/ban", json={"report": report_id},
                          headers={"x-admin-key": ADMIN}).json()
        assert ban["strikes"] == 1
        assert client.get("/v1/puzzle").status_code == 403
        client.post("/v1/admin/lift", json={"ban_hash": ban["ban_hash"]},
                    headers={"x-admin-key": ADMIN})
        assert client.get("/v1/puzzle").status_code == 200
        client.post("/v1/admin/ban", json={"ban_hash": ban["ban_hash"]},
                    headers={"x-admin-key": ADMIN})
        bans = client.get("/v1/admin/bans", headers={"x-admin-key": ADMIN}).json()
        assert bans[0]["strikes"] == 2 and bans[0]["banned"]
        client.post("/v1/admin/clear-strikes", json={"ban_hash": ban["ban_hash"]},
                    headers={"x-admin-key": ADMIN})
        assert client.get("/v1/admin/bans", headers={"x-admin-key": ADMIN}).json() == []

    def test_severity_is_served_to_auto(self, world):
        _c, _s, _i, client = world
        client.post("/v1/admin/severity", json={"fade": 0.2, "medium_at": 3, "high_at": 6},
                    headers={"x-admin-key": ADMIN})
        assert client.get("/v1/map/pub_euw1b_1").json()["severity"]["high_at"] == 6


def test_origin_secret_is_required_when_set():
    clock = Clock()
    store = Store(engine_for("sqlite://"), clock)
    identity = make_identity(clock, 1)
    client = TestClient(create_app(store, identity, Config({"CW_ORIGIN_SECRET": "s" * 40}), clock))
    assert client.get("/v1/puzzle").status_code == 403
    assert client.get("/v1/puzzle", headers={"x-origin-secret": "s" * 40}).status_code == 200
    assert client.get("/healthz").status_code == 200
