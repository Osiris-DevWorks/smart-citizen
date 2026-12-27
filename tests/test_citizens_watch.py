"""Citizen's Watch on the app's side: Game.log lines, what is reported, the map, alerts."""
import pytest

from src.utils import citizens_watch as cw
from src.utils import danger_score as ds
from src.utils import game_log_events as gl
from src.utils.sc_telemetry import GameInfo, PlayerState, ShipState, TelemetrySnapshot

ME = "Osiris_Test"
DEATH = ("<2026-12-27T10:00:00.000Z> [Notice] <Actor Death> CActor::Kill: '{victim}' [2001] "
         "in zone 'AEGS_Gladius_123' killed by '{killer}' [3001] using 'KLWE_S3_1' "
         "[Class KLWE_S3] with damage type '{damage}' from direction x: 0, y: 0, z: 0 "
         "[Team_ActorTech][Actor]")
SHIP_LOSS = ("<2026-12-27T10:00:00.000Z> [Notice] <Vehicle Destruction> "
             "CVehicle::OnAdvanceDestroyLevel: Vehicle 'AEGS_Gladius_123' [555] in zone 'x' "
             "[pos x: 0] driven by '{driver}' [2001] advanced from destroy level 0 to {level} "
             "caused by '{cause}' [3001] with '{damage}' [Team_VehicleFeatures][Vehicle]")
JOIN = "<2026-12-27T09:00:00.000Z> [Notice] <Join PU> address[1.2.3.4] port[64300] " \
       "shard[pub_euw1b_9876543_100] locationId[-1]"

PLACE = ("Stanton", "Hurston", "Lorville")


def snap(*, hull=None, hit="off", prox="off", health=None, armistice=False, downed=0,
         in_ship=True, quantum=None, destination="", shard="", location=PLACE):
    ship = ShipState(class_name="AEGS_Gladius", hull=hull, lights=(("HIT", hit), ("PROX", prox)),
                     quantum_state=quantum, quantum_destination=destination) if in_ship else None
    player = PlayerState(name=ME, location=location, jurisdiction="Hurston Dynamics",
                         armistice=armistice, locomotion="seated" if in_ship else "on_foot",
                         vitals=(("health", health),) if health is not None else ())
    return TelemetrySnapshot(ship=ship, player=player, game=GameInfo(shard=shard),
                             event_counts=(("downed", downed),))


class TestGameLog:
    def test_my_death_by_a_player(self):
        event = gl.parse_line(DEATH.format(victim=ME, killer="SomeHandle", damage="Bullet"), ME)
        assert event == gl.LogDeath(mine=True, attacker="player", weapon=True)

    def test_npc_killers(self):
        for killer in ("PU_Human-NineTails-Pilot_1234567890", "NPC_Gunner", "unknown",
                       "Kopion_Adult_123"):
            line = DEATH.format(victim=ME, killer=killer, damage="Bullet")
            assert gl.parse_line(line, ME).attacker == "npc", killer

    def test_accidents_are_no_attack(self):
        for damage in ("Collision", "Crash", "Fall", "SelfDestruct", "Suicide", "Suffocation"):
            line = DEATH.format(victim=ME, killer="SomeHandle", damage=damage)
            assert gl.parse_line(line, ME).weapon is False, damage
        line = DEATH.format(victim=ME, killer=ME, damage="Bullet")
        assert gl.parse_line(line, ME).weapon is False

    def test_someone_elses_death(self):
        line = DEATH.format(victim="Other", killer=ME, damage="Bullet")
        assert gl.parse_line(line, ME).mine is False

    def test_ship_loss_and_join(self):
        line = SHIP_LOSS.format(driver=ME, level=2, cause="SomeHandle", damage="Combat")
        assert gl.parse_line(line, ME) == gl.LogShipLoss(True, "player", True, "555", 2)
        assert gl.parse_line(JOIN, ME) == gl.LogJoin("pub_euw1b_9876543_100")
        assert gl.parse_line("<Something else>", ME) is None

    def test_no_name_is_kept(self):
        event = gl.parse_line(DEATH.format(victim=ME, killer="SomeHandle", damage="Bullet"), ME)
        assert "SomeHandle" not in repr(event) and ME not in repr(event)


class TestReportWatch:
    def test_no_shard_no_report(self):
        watch = cw.ReportWatch()
        line = gl.parse_line(DEATH.format(victim=ME, killer="Bob_1", damage="Bullet"), ME)
        assert watch.take(snap(), [line], now=1000) == []

    def test_death_with_shard_from_the_log(self):
        watch = cw.ReportWatch()
        death = DEATH.format(victim=ME, killer="Bob_1", damage="Bullet")
        events = gl.parse_lines([JOIN, death], ME)
        (report,) = watch.take(snap(), events, now=1_000_100)
        assert report.event == ds.EVENT_DEATH and report.attacker == "player"
        assert report.place == PLACE and report.shard == "pub_euw1b_9876543_100"
        assert report.time % cw.TIME_STEP_S == 0
        assert ME not in repr(report.body("t"))

    def test_hull_hit_needs_hit_light_and_no_prox(self):
        watch = cw.ReportWatch()
        watch.take(snap(hull=1.0, shard="s1"), now=0)
        assert watch.take(snap(hull=0.9, hit="off", shard="s1"), now=1) == []
        assert watch.take(snap(hull=0.8, hit="major", prox="major", shard="s1"), now=2) == []
        (report,) = watch.take(snap(hull=0.7, hit="major", shard="s1"), now=3)
        assert report.event == ds.EVENT_HULL_HIT

    def test_lighter_events_in_one_window_are_not_sent_again(self):
        watch = cw.ReportWatch()
        watch.take(snap(hull=1.0, shard="s1"), now=0)
        assert watch.take(snap(hull=0.9, hit="major", shard="s1"), now=1)
        assert watch.take(snap(hull=0.8, hit="major", shard="s1"), now=2) == []
        assert watch.take(snap(hull=0.7, hit="major", shard="s1"), now=601)

    def test_shot_on_foot_outside_armistice_only(self):
        watch = cw.ReportWatch()
        watch.take(snap(in_ship=False, health=1.0, shard="s1"), now=0)
        (report,) = watch.take(snap(in_ship=False, health=0.8, shard="s1"), now=1)
        assert report.event == ds.EVENT_SHOT_ON_FOOT
        watch = cw.ReportWatch()
        watch.take(snap(in_ship=False, health=1.0, armistice=True, shard="s1"), now=0)
        assert watch.take(snap(in_ship=False, health=0.5, armistice=True, shard="s1"), now=1) == []

    def test_downed_counts_once_and_not_as_a_shot(self):
        watch = cw.ReportWatch()
        watch.take(snap(in_ship=False, health=1.0, shard="s1"), now=0)
        (report,) = watch.take(snap(in_ship=False, health=0.1, downed=1, shard="s1"), now=1)
        assert report.event == ds.EVENT_DOWNED

    def test_a_ship_is_lost_once(self):
        watch = cw.ReportWatch()
        line = SHIP_LOSS.format(driver=ME, level=1, cause="Bob_1", damage="Combat")
        again = SHIP_LOSS.format(driver=ME, level=2, cause="Bob_1", damage="Combat")
        assert watch.take(snap(shard="s1"), gl.parse_lines([line], ME), now=0)
        assert watch.take(snap(shard="s1"), gl.parse_lines([again], ME), now=700) == []


def map_answer(places, built=1000.0):
    return {"v": 1, "shard": "s1", "built": built, "paused": False,
            "severity": {"fade": 0.1, "medium_at": 2, "high_at": 4, "quiet_after_min": 30},
            "places": places}


class TestDangerMap:
    def test_levels_roll_up(self):
        answer = map_answer([{"place": list(PLACE), "r": [[0, 2.0, "death", "player"]]},
                             {"place": ["Stanton", "Hurston", "Everus Harbor"], "r": [[0, 2.0]]}])
        danger = cw.DangerMap.read(answer, 1000.0)
        hurston = danger.find(("Stanton", "Hurston"))
        assert cw.node_level(danger, hurston, ds.DEFAULT_SEVERITY, 1000.0) == ds.LEVEL_HIGH
        lorville = danger.find(PLACE)
        assert cw.node_level(danger, lorville, ds.DEFAULT_SEVERITY, 1000.0) == ds.LEVEL_MEDIUM
        assert cw.node_level(danger, danger.find(("Pyro",)), ds.DEFAULT_SEVERITY, 0) == "quiet"

    def test_levels_age_after_fetching(self):
        danger = cw.DangerMap.read(map_answer([{"place": list(PLACE), "r": [[0, 2.0]]}]), 1000.0)
        node = danger.find(PLACE)
        assert cw.node_level(danger, node, ds.DEFAULT_SEVERITY, 1000.0 + 31 * 60) == "quiet"

    def test_bad_values_are_dropped(self):
        answer = map_answer([{"place": ["<b>Stanton</b>"], "r": [[0, 99], ["x", 1], [0, 1]]},
                             {"place": 5}, "junk", {"place": [], "r": [[0, 1]]}])
        danger = cw.DangerMap.read(answer, 0)
        (place,) = danger.all_places()
        assert place.name == "bStanton/b"
        assert [(hit.ago, hit.weight) for hit in place.own] == [(0.0, 1.0)]
        with pytest.raises(cw.ServerError):
            cw.DangerMap.read(["not", "a", "map"], 0)

    def test_severity_modes(self):
        danger = cw.DangerMap.read(map_answer([]), 0)
        danger.auto = ds.Severity(high_at=9)
        custom = ds.Severity(high_at=3)
        assert cw.severity_for(cw.SEVERITY_AUTO, danger, custom).high_at == 9
        assert cw.severity_for(cw.SEVERITY_DEFAULT, danger, custom).high_at == 4
        assert cw.severity_for(cw.SEVERITY_CUSTOM, danger, custom).high_at == 3

    def test_view_filters_hits_but_not_levels(self):
        answer = map_answer([{"place": list(PLACE), "r": [[5, 2.0, "death", "player", "X_1"],
                                                          [90, 1.0, "downed", "npc", "Y<"]]}])
        danger = cw.DangerMap.read(answer, 1000.0)
        node = danger.find(PLACE)
        assert len(danger.hits(node, 1000.0, cw.View(range_min=60))) == 1
        assert len(danger.hits(node, 1000.0, cw.View(range_min=180))) == 2
        hits = danger.hits(node, 1000.0, cw.View(range_min=180, players_only=True))
        assert [hit.ship for hit in hits] == ["X_1"]
        assert danger.hits(node, 1000.0, cw.View(1440))[1].ship == "Y"


class TestAlerts:
    def test_quantum_alert_once_a_trip(self):
        danger = cw.DangerMap.read(map_answer(
            [{"place": list(PLACE), "r": [[0, 2.0], [0, 2.0], [0, 2.0]]}]), 0)
        watch = cw.AlertWatch()
        trip = snap(quantum="traveling", destination="Lorville", location=("Stanton",))
        assert watch.take(trip, danger, ds.DEFAULT_SEVERITY, "high", "off", 0) == [
            ("quantum", "Lorville", "high")]
        assert watch.take(trip, danger, ds.DEFAULT_SEVERITY, "high", "off", 1) == []
        watch.take(snap(quantum="idle", location=("Stanton",)), danger, ds.DEFAULT_SEVERITY,
                   "high", "off", 2)
        assert watch.take(trip, danger, ds.DEFAULT_SEVERITY, "high", "off", 3)

    def test_here_alert_when_the_place_reaches_the_level(self):
        danger = cw.DangerMap.read(map_answer([{"place": list(PLACE), "r": [[0, 0.5]]}]), 0)
        watch = cw.AlertWatch()
        assert watch.take(snap(), danger, ds.DEFAULT_SEVERITY, "off", "medium", 0) == []
        danger = cw.DangerMap.read(map_answer([{"place": list(PLACE), "r": [[0, 2.0], [0, 1.0]]}]),
                                   0)
        assert watch.take(snap(), danger, ds.DEFAULT_SEVERITY, "off", "medium", 1) == [
            ("here", "Lorville", "medium")]
        assert watch.take(snap(), danger, ds.DEFAULT_SEVERITY, "off", "medium", 2) == []


def test_server_url_takes_only_https_or_this_pc():
    assert cw.server_url({cw.SERVER_ENV: "https://x.example"}) == "https://x.example"
    assert cw.server_url({cw.SERVER_ENV: "http://evil.example"}) == cw.DEFAULT_SERVER
    assert cw.server_url({}) == cw.DEFAULT_SERVER


def test_the_client_talks_to_the_server():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from citizens_watch import security
    from citizens_watch.app import Config, create_app
    from citizens_watch.store import Store, engine_for

    now = [1_800_000_000.0]
    clock = lambda: now[0]  # noqa: E731
    identity = security.Identity(security.Secrets.random(), security.DailyKey(clock), clock,
                                 bits=3)
    store = Store(engine_for("sqlite://"), clock)
    http = TestClient(create_app(store, identity, Config({}), clock))

    def opener(url, data=None):
        path = url[len("https://test"):]
        answer = http.get(path) if data is None else http.post(path, content=data)
        if answer.status_code >= 400:
            raise cw.ServerError(f"HTTP {answer.status_code}")
        return answer.content

    client = cw.Client("https://test", opener, clock)
    report = cw.Report(PLACE, "Hurston Dynamics", "death", "player", "AEGS_Gladius",
                       int(now[0]), "s1")
    assert client.send(report) is True and client.sent == 1
    danger = client.map_for("s1")
    assert cw.node_level(danger, danger.find(PLACE), ds.DEFAULT_SEVERITY, now[0]) == "medium"


# -- Game.log tail -------------------------------------------------------------

def test_log_lines_skip_old_lines_and_keep_the_shard(tmp_path):
    from src.utils.game_log_events import LogLines
    log = tmp_path / "Game.log"
    log.write_text("<2026-12-27T10:00:00Z> [Notice] <Join PU> address[1.2.3.4] "
                   "port[64300] shard[pub_euw1b_11218823_110] locationId[-1]\n"
                   "old line\n", encoding="utf-8")
    lines = LogLines(log)
    assert lines.poll() == []
    assert lines.shard == "pub_euw1b_11218823_110"
    with open(log, "a", encoding="utf-8") as fh:
        fh.write("new one\nhalf")
    assert lines.poll() == ["new one"]
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(" done\n")
    assert lines.poll() == ["half done"]


def test_log_lines_read_a_new_file_from_its_top(tmp_path):
    from src.utils.game_log_events import LogLines
    log = tmp_path / "Game.log"
    log.write_text("a long first session line\n" * 20, encoding="utf-8")
    lines = LogLines(log)
    lines.poll()
    log.write_text("fresh\n", encoding="utf-8")
    assert lines.poll() == ["fresh"]


def test_log_lines_with_no_file():
    from src.utils.game_log_events import LogLines
    assert LogLines("/nowhere/Game.log").poll() == []


# -- the worker ----------------------------------------------------------------

def test_worker_reads_the_shard_and_fetches_its_map(tmp_path, monkeypatch):
    import json
    import time

    from PyQt6.QtCore import QCoreApplication
    from PyQt6.QtWidgets import QApplication

    from src.gui.workers import CitizensWatchWorker
    app = QApplication.instance() or QApplication([])
    log = tmp_path / "Game.log"
    log.write_text("<Join PU> address[1.2.3.4] port[1] shard[s1] locationId[-1]\n",
                   encoding="utf-8")
    asked = []

    def opener(url, data=None):
        asked.append(url)
        return json.dumps(map_answer([{"place": list(PLACE), "r": [[0, 2.0]]}])).encode()

    monkeypatch.setattr(cw, "default_opener", lambda agent: opener)
    worker = CitizensWatchWorker(log, "https://test")
    got = {}
    worker.shard.connect(lambda shard: got.setdefault("shard", shard))
    worker.map_loaded.connect(lambda danger, error: got.setdefault("map", danger))
    worker.set_wanted(share=False, want_map=True)
    worker.start()
    end = time.monotonic() + 5
    while "map" not in got and time.monotonic() < end:
        QCoreApplication.processEvents()
        time.sleep(0.02)
    worker.stop()
    worker.wait(3000)
    assert app is not None
    assert got["shard"] == "s1"
    assert got["map"].find(PLACE) is not None
    assert asked == ["https://test/v1/map/s1"]
