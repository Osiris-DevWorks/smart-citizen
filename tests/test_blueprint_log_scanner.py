"""Blueprint log scanner core (#222). Regex/parsing verified against real
Game.log / logbackups output (2026-07), and the Spanish notification (#564)
against a reporter's real Spanish log lines and the Spanish global.ini
``languages/sources.json`` maps (2026-11).

Pure parsing / filtering over fabricated log text and files — no SC install or
Qt needed. The workers and the MainWindow wiring of the notification's texts
are in ``test_blueprint_scan_language.py``.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.utils.blueprint_log_scanner import (  # noqa: E402
    BLUEPRINT_EPOCH,
    ENGLISH_NOTIFICATION,
    NOTIFICATION_LOC_KEY,
    _loc_value,
    find_log_files,
    notification_templates,
    parse_events,
    scan_channel,
    scan_files,
)

pytestmark = [pytest.mark.unit, pytest.mark.regression]

NBSP = chr(0xA0)

# #564: the notification's text in the Spanish global.ini languages/sources.json
# maps (Thord82's), which a Spanish player's logs carry.
SPANISH = "Plano recibido: %s"
ENGLISH_AND_SPANISH = (ENGLISH_NOTIFICATION, SPANISH)


def _event(ts_iso: str, name: str, notif_id: int = 1) -> str:
    """One authoritative received-blueprint line, as SC writes it."""
    return (f"<{ts_iso}> [Notice] <SHUDEvent_OnNotification> Added notification "
            f'"Received Blueprint: {name}: " [{notif_id}] to queue. New queue size: 2, '
            "MissionId: [00000000-0000-0000-0000-000000000000], ObjectiveId: [] "
            "[Team_CoreGameplayFeatures][Missions][Comms]")


def _notification(ts_iso: str, text: str, notif_id: int = 1) -> str:
    """One "Added notification" line carrying *text*, as SC writes any
    notification, a blueprint or not (#564)."""
    return (f"<{ts_iso}> [Notice] <SHUDEvent_OnNotification> Added notification "
            f'"{text}: " [{notif_id}] to queue. New queue size: 2, '
            "MissionId: [00000000-0000-0000-0000-000000000000], ObjectiveId: [] "
            "[Team_CoreGameplayFeatures][Missions][Comms]")


def _event_as(template: str, ts_iso: str, name: str, notif_id: int = 1) -> str:
    """A received-blueprint line in the language *template* is the text of."""
    return _notification(ts_iso, template.replace("%s", name), notif_id)


def _names(events):
    return [e.name for e in events]


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


class TestParseEvents:

    def test_embedded_quotes_survive(self):
        # Paint/skin variant names carry their own literal quotes — a naive
        # capture-to-next-quote would truncate at "Demeco.
        name = 'Demeco "Purgatory Camo" LMG'
        evs = list(parse_events(_event("2026-03-27T00:18:06.320Z", name)))
        assert evs[0].name == name  # non-greedy stops at the trailing `: "`


class TestOtherLanguages:
    """#564: the game logs the notification in the language it shows, so a
    notification is a received blueprint when its text matches one of the
    templates a scan is given (English alone by default)."""

    TS = "2026-11-13T00:41:23.867Z"

    def test_a_template_that_holds_another_is_tried_first(self):
        # An override that adds to the English text, given in either order:
        # tried after English, its extra text would end up in the name.
        override = "Received Blueprint: %s (new)"
        line = _event_as(override, self.TS, "Coda Pistol")
        assert _names(parse_events(line, (ENGLISH_NOTIFICATION, override))) == ["Coda Pistol"]
        assert _names(parse_events(line, (override, ENGLISH_NOTIFICATION))) == ["Coda Pistol"]
        assert _names(parse_events(line)) == ["Coda Pistol (new)"]   # English alone, the control


class TestScanFiles:
    def _write(self, tmp_path, name, lines):
        p = tmp_path / name
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return p

    def test_watermark_is_exclusive(self, tmp_path):
        wm = _dt("2026-03-10T00:00:00Z")
        p = self._write(tmp_path, "a.log", [
            _event("2026-03-10T00:00:00Z", "AtWatermark"),   # == since -> skipped
            _event("2026-03-11T00:00:00Z", "AfterWatermark"),
        ])
        res = scan_files([p], since=wm)
        assert res.names == {"AfterWatermark"}

    def test_latest_ignores_watermark(self, tmp_path):
        # latest_timestamp tracks the newest at/after-epoch event even when the
        # watermark filters it out of `names`, so the mark advances monotonically.
        wm = _dt("2026-04-01T00:00:00Z")
        p = self._write(tmp_path, "a.log", [_event("2026-03-15T00:00:00Z", "Old")])
        res = scan_files([p], since=wm)
        assert res.names == set()
        assert res.latest_timestamp == _dt("2026-03-15T00:00:00Z")

    def test_dedup_across_files(self, tmp_path):
        a = self._write(tmp_path, "a.log", [_event("2026-03-05T10:00:00Z", "Coda Pistol")])
        b = self._write(tmp_path, "b.log", [_event("2026-03-06T10:00:00Z", "Coda Pistol")])
        res = scan_files([a, b])
        assert res.names == {"Coda Pistol"}
        assert res.events_matched == 2  # both events counted, one unique name

    def test_latest_timestamp_is_max(self, tmp_path):
        p = self._write(tmp_path, "a.log", [
            _event("2026-03-05T10:00:00Z", "A"),
            _event("2026-03-20T10:00:00Z", "B"),
            _event("2026-03-12T10:00:00Z", "C"),
        ])
        res = scan_files([p])
        assert res.latest_timestamp == _dt("2026-03-20T10:00:00Z")

    def test_progress_callback_invoked(self, tmp_path):
        a = self._write(tmp_path, "a.log", [_event("2026-03-05T10:00:00Z", "A")])
        calls = []
        scan_files([a], progress=lambda done, total, name: calls.append((done, total, name)))
        assert calls[0] == (0, 1, "a.log")
        assert calls[-1] == (1, 1, "")   # terminal 100% tick

    def test_missing_file_tolerated(self, tmp_path):
        good = self._write(tmp_path, "a.log", [_event("2026-03-05T10:00:00Z", "A")])
        res = scan_files([tmp_path / "gone.log", good])
        assert res.names == {"A"}

    def _spanish_player_log(self, tmp_path):
        """The reporter's shape (#564): English events in October, Spanish
        ones in November, each with its UI echo."""
        return self._write(tmp_path, "a.log", [
            _event("2026-10-19T22:28:47.907Z", "Sens", notif_id=118),
            '<2026-10-19T22:28:47.913Z> [Notice] <UpdateNotificationItem> '
            'Notification "Received Blueprint: Sens: " [118], Action: RemoveIgnore',
            _event_as(SPANISH, "2026-11-13T00:40:02.100Z", "Pistola Coda", notif_id=30),
            '<2026-11-13T00:40:09.000Z> [Notice] <UpdateNotificationItem> '
            'Notification "Plano recibido: Pistola Coda: " [30], Action: Next',
            _event_as(SPANISH, "2026-11-13T00:41:23.867Z", "Casco Antium", notif_id=31),
        ])

    def test_spanish_and_english_events_in_one_scan(self, tmp_path):
        res = scan_files([self._spanish_player_log(tmp_path)], templates=ENGLISH_AND_SPANISH)
        assert res.names == {"Sens", "Pistola Coda", "Casco Antium"}
        assert res.events_matched == 3
        assert res.latest_timestamp == _dt("2026-11-13T00:41:23.867Z")

    def test_english_alone_stops_at_the_last_english_event(self, tmp_path):
        # The control: what the scan did before #564, the watermark left at
        # the last English event.
        res = scan_files([self._spanish_player_log(tmp_path)])
        assert res.names == {"Sens"}
        assert res.latest_timestamp == _dt("2026-10-19T22:28:47.907Z")

    def test_a_watermark_left_at_the_last_english_event_finds_the_spanish_ones(self, tmp_path):
        # The reporter's next scan after the fix: the watermark an English-only
        # scan left behind, then the Spanish events after it.
        res = scan_files([self._spanish_player_log(tmp_path)],
                         since=_dt("2026-10-19T22:28:47.907Z"), templates=ENGLISH_AND_SPANISH)
        assert res.names == {"Pistola Coda", "Casco Antium"}

    def test_the_epoch_floor_holds_for_spanish_events(self, tmp_path):
        p = self._write(tmp_path, "a.log", [
            _event_as(SPANISH, "2026-02-15T10:00:00Z", "Antigua"),
            _event_as(SPANISH, "2026-03-05T10:00:00Z", "Pistola Coda"),
        ])
        assert scan_files([p], templates=ENGLISH_AND_SPANISH).names == {"Pistola Coda"}


class TestFindLogFiles:
    def _touch(self, path, when: datetime, body="x"):
        path.write_text(body, encoding="utf-8")
        os.utime(path, (when.timestamp(), when.timestamp()))

    def test_discovers_logbackups_and_live_game_log(self, tmp_path):
        backups = tmp_path / "logbackups"
        backups.mkdir()
        self._touch(backups / "old.log", _dt("2026-03-10T00:00:00Z"))
        self._touch(tmp_path / "Game.log", _dt("2026-03-20T00:00:00Z"))
        names = [p.name for p in find_log_files(tmp_path)]
        assert names == ["old.log", "Game.log"]  # oldest-first

    def test_mtime_prefilter_uses_watermark_when_later(self, tmp_path):
        backups = tmp_path / "logbackups"
        backups.mkdir()
        self._touch(backups / "before.log", _dt("2026-03-05T00:00:00Z"))
        self._touch(backups / "after.log", _dt("2026-05-01T00:00:00Z"))
        since = _dt("2026-04-01T00:00:00Z")
        names = [p.name for p in find_log_files(tmp_path, since=since)]
        assert names == ["after.log"]

    def test_a_log_last_written_at_the_watermark_is_read(self, tmp_path):
        since = _dt("2026-04-01T00:00:00Z")
        self._touch(tmp_path / "Game.log", since)
        assert [p.name for p in find_log_files(tmp_path, since=since)] == ["Game.log"]


class TestScanChannel:
    def test_scan_channel_end_to_end(self, tmp_path):
        backups = tmp_path / "logbackups"
        backups.mkdir()
        (backups / "a.log").write_text(_event("2026-03-05T10:00:00Z", "Coda Pistol") + "\n",
                                       encoding="utf-8")
        os.utime(backups / "a.log", (_dt("2026-03-05T10:00:00Z").timestamp(),) * 2)
        res = scan_channel(tmp_path)
        assert res.names == {"Coda Pistol"}
        assert res.files_scanned == 1

    def test_scan_channel_hands_the_templates_on(self, tmp_path):
        live = tmp_path / "Game.log"
        live.write_text(_event_as(SPANISH, "2026-11-13T00:41:23.867Z", "Pistola Coda") + "\n",
                        encoding="utf-8")
        assert scan_channel(tmp_path).names == set()
        assert scan_channel(tmp_path, templates=ENGLISH_AND_SPANISH).names == {"Pistola Coda"}


class TestNotificationTemplates:
    """#564: English, then the notification's text from each loc file given."""

    KEY_LINE = f"{NOTIFICATION_LOC_KEY},P=Plano recibido: %s"

    def _ini(self, tmp_path, name, *lines, encoding="utf-8-sig"):
        p = tmp_path / name
        p.write_text("\n".join(lines) + "\n", encoding=encoding)
        return p

    def test_each_files_text_follows_english_in_order(self, tmp_path):
        es = self._ini(tmp_path, "es.ini", "a,P=1", self.KEY_LINE, "b=2")
        de = self._ini(tmp_path, "de.ini", f"{NOTIFICATION_LOC_KEY}=Bauplan erhalten: %s")
        assert notification_templates([es, de]) == (
            ENGLISH_NOTIFICATION, SPANISH, "Bauplan erhalten: %s")

    def test_each_text_is_listed_once(self, tmp_path):
        es = self._ini(tmp_path, "es.ini", self.KEY_LINE)
        en = self._ini(tmp_path, "en.ini", f"{NOTIFICATION_LOC_KEY},P=Received Blueprint: %s")
        assert notification_templates([es, en, es]) == ENGLISH_AND_SPANISH

    def test_files_that_give_nothing(self, tmp_path):
        missing = tmp_path / "gone.ini"
        without = self._ini(tmp_path, "without.ini", "other_key=Plano recibido: %s")
        empty = self._ini(tmp_path, "empty.ini", f"{NOTIFICATION_LOC_KEY}=")
        commented = self._ini(tmp_path, "commented.ini", ";" + self.KEY_LINE)
        a_folder = tmp_path / "folder.ini"
        a_folder.mkdir()
        assert notification_templates([missing, without, empty, commented, a_folder]) == (
            ENGLISH_NOTIFICATION,)

    def test_the_key_is_the_one_the_games_english_file_uses(self):
        # tests/fixtures/kraken_global_latest.ini is a whole global.ini:
        # the key is there, with the English text as its value.
        fixture = Path(__file__).resolve().parent / "fixtures" / "kraken_global_latest.ini"
        assert _loc_value(fixture, NOTIFICATION_LOC_KEY) == ENGLISH_NOTIFICATION


def test_epoch_constant_is_march_2026():
    assert BLUEPRINT_EPOCH == datetime(2026, 3, 1, tzinfo=timezone.utc)
