"""#636: the game telemetry feed, decoded by field number (``src/utils/sc_telemetry.py``),
the user.cfg lines that turn it on, and the guard that keeps Smart Citizen read-only."""
import re
from pathlib import Path

import pytest

from src.utils import sc_telemetry as st
from src.utils.sc_telemetry import (TelemetryDecodeError, TelemetryState,
                                    decode_frame, enc_bytes, enc_float,
                                    enc_floats, enc_int, enc_str)

REPO = Path(__file__).resolve().parents[1]


def _ship_frame(speed=212.0, landed=False):
    instruments = enc_float(1, speed) + enc_float(2, 0.5) + enc_float(3, 0.25) \
        + enc_bytes(4, enc_float(1, 1.5) + enc_float(2, 9.0)) \
        + enc_bytes(5, enc_float(3, 0.75))
    flight_state = enc_int(1, int(landed)) + enc_int(2, 3)
    flight = enc_bytes(1, flight_state) + enc_bytes(3, instruments)
    lights = enc_int(1, 1) + enc_int(2, 2) + enc_int(10, 6)
    power = enc_int(1, 1) + enc_int(2, 1)
    vehicle = (enc_str(1, "Gladius") + enc_str(2, "AEGS_Gladius") + enc_str(3, "Aegis")
               + enc_int(5, 1) + enc_bytes(6, enc_int(2, 2)) + enc_bytes(7, lights)
               + enc_bytes(8, flight) + enc_bytes(9, power)
               + enc_bytes(10, enc_float(1, 0.9) + enc_floats(2, [1.0, 0.5, 0.25, 2.0]))
               + enc_float(11, 0.8) + enc_bytes(12, enc_int(1, 2)))
    weapons = (enc_bytes(5, enc_int(1, 1) + enc_int(2, 12))
               + enc_bytes(5, enc_int(1, 2) + enc_int(2, 4)))
    return enc_bytes(1, enc_int(1, 7)) + enc_bytes(3, enc_bytes(2, vehicle)) + enc_bytes(4, weapons)


def _player_frame(wallet=125000):
    vitals = enc_bytes(1, enc_float(1, 80.0) + enc_float(2, 100.0)) \
        + enc_bytes(5, enc_float(1, 36.6)) + enc_float(7, 72.0) + enc_float(8, 9.81)
    state = enc_int(1, 3) + enc_int(2, 1) + enc_str(3, "pilot_seat") + enc_int(4, wallet)
    outside = enc_float(1, -40.0) + enc_float(2, 0.1) + enc_int(3, 0)
    return enc_bytes(6, enc_bytes(1, vitals) + enc_bytes(2, state) + enc_bytes(3, outside))


def _game_frame():
    debug = enc_float(1, 60.0) + enc_bytes(7, enc_float(1, 35.0)) \
        + enc_bytes(8, enc_float(1, 30.0)) + enc_str(10, "pub_euw1b_123")
    return enc_bytes(9, enc_int(1, 3) + enc_bytes(5, debug))


class TestDecodeFrame:
    def test_a_ship_frame(self):
        frame = decode_frame(_ship_frame())
        ship = frame.ship
        assert frame.sequence == 7 and frame.ship_carried and frame.player is None
        names = (ship.name, ship.class_name, ship.manufacturer)
        assert names == ("Gladius", "AEGS_Gladius", "Aegis")
        assert ship.master_mode == "scm"
        assert ship.speed == pytest.approx(212.0) and ship.g_force == pytest.approx(1.5)
        assert ship.shields == pytest.approx(0.9)
        assert ship.shield_faces == pytest.approx((1.0, 0.5, 0.25, 1.0))     # 2.0 held to 1
        assert ship.hull == pytest.approx(0.8)
        assert ship.hydrogen_fuel == pytest.approx(0.5) and ship.quantum_fuel == pytest.approx(0.25)
        assert ship.boost == pytest.approx(0.75)
        assert ship.landed is False and ship.gear == "deployed"
        assert ship.lights_on is True and ship.doors_locked is True
        assert (ship.decoys, ship.noise) == (12, 4)
        assert ship.lights[0] == ("PWR", st.LIGHT_NOMINAL)
        assert ship.lights[1] == ("WPN", st.LIGHT_OFF)
        assert ship.lights[-1] == ("MISL", st.LIGHT_MAJOR)
        assert dict(ship.power)["powerplants"] and not dict(ship.power)["weapons"]

    def test_a_player_and_game_frame(self):
        frame = decode_frame(_player_frame() + _game_frame())
        player, game = frame.player, frame.game
        assert frame.ship is None and not frame.ship_carried
        assert player.wallet == 125000 and player.seat == "pilot_seat"
        assert player.locomotion == "seated" and player.crew_role == "pilot"
        assert dict(player.vitals)["health"] == pytest.approx(0.8)
        assert dict(player.vitals)["oxygen"] is None                     # not sent
        assert player.body_temperature == pytest.approx(36.6)
        assert player.heart_rate == pytest.approx(72.0)
        assert player.breathable is False and player.outside_temperature == pytest.approx(-40.0)
        assert game.state == "in_game" and game.fps == pytest.approx(60.0)
        assert game.ping_ms == pytest.approx(35.0) and game.server_fps == pytest.approx(30.0)
        assert game.shard == "pub_euw1b_123"

    def test_missing_optional_fields_read_as_none(self):
        ship = decode_frame(enc_bytes(3, enc_bytes(2, enc_str(1, "Aurora")))).ship
        assert ship.name == "Aurora"
        assert ship.speed is None and ship.shields is None and ship.hull is None
        assert ship.quantum_fuel is None and ship.gear is None and ship.lights == ()

    def test_an_empty_frame_carries_nothing(self):
        frame = decode_frame(b"")
        parts = (frame.ship, frame.player, frame.game, frame.ship_carried)
        assert parts == (None, None, None, False)

    def test_a_frame_the_schema_knows_is_recognised(self):
        assert decode_frame(b"").recognised                  # an empty frame is no change
        assert decode_frame(enc_bytes(1, enc_int(1, 7))).recognised     # the header alone
        assert decode_frame(enc_bytes(6, b"")).recognised               # an empty actor

    def test_a_changed_schema_is_not_recognised(self):
        # Fields where the schema has none, or a section number that is no
        # longer a message: the game's telemetry has changed.
        assert not decode_frame(enc_str(20, "moved") + enc_int(21, 3)).recognised
        assert not decode_frame(enc_int(3, 1) + enc_int(6, 2)).recognised

    @pytest.mark.parametrize("data", [b"\x0a\x05ab", b"\x08", b"\x0f\x00"])
    def test_garbage_raises_a_decode_error(self, data):
        with pytest.raises(TelemetryDecodeError):
            decode_frame(data)


class TestTelemetryState:
    def test_keeps_each_section_and_drops_a_stale_ship(self):
        state = TelemetryState()
        state.take(decode_frame(_ship_frame() + _player_frame()), now=10.0)
        state.take(decode_frame(_game_frame()), now=11.0)
        snap = state.snapshot()
        assert snap.ship.name == "Gladius" and snap.player.wallet == 125000
        assert snap.game.fps == pytest.approx(60.0) and state.frames == 2
        state.take(decode_frame(_player_frame(wallet=5)), now=10.0 + st.SHIP_STALE_S + 0.1)
        assert state.snapshot().ship is None and state.snapshot().player.wallet == 5


class TestUserCfgLines:
    def _lines(self, path):
        return path.read_text(encoding="utf-8").splitlines()

    def test_adds_the_three_lines_once_and_keeps_the_rest(self, tmp_path):
        from src.utils.user_cfg import set_telemetry_lines
        cfg = tmp_path / "user.cfg"
        cfg.write_text("g_language = english\nr_VSync = 1\n", encoding="utf-8")
        assert set_telemetry_lines(cfg, True)
        assert set_telemetry_lines(cfg, True)
        lines = self._lines(cfg)
        assert lines[:2] == ["g_language = english", "r_VSync = 1"]
        assert lines[3:] == [f"{key} = {value}" for key, value in st.USER_CFG_LINES]

    def test_turning_off_takes_them_out_in_any_spelling(self, tmp_path):
        from src.utils.user_cfg import set_telemetry_lines
        cfg = tmp_path / "user.cfg"
        cfg.write_text("g_language = english\n\nGRPC.Client.Server.Enabled=1\n"
                       "grpc.client.server.port = 2942\nserver.game.telemetry.enabled = 1\n",
                       encoding="utf-8")
        assert set_telemetry_lines(cfg, False)
        assert self._lines(cfg) == ["g_language = english"]

    def test_off_with_nothing_to_take_out_writes_nothing(self, tmp_path):
        from src.utils.user_cfg import set_telemetry_lines
        assert set_telemetry_lines(tmp_path / "user.cfg", False)
        assert not (tmp_path / "user.cfg").exists()

    def test_a_file_that_cannot_be_written_is_reported(self, tmp_path, caplog):
        from src.utils.user_cfg import set_telemetry_lines
        cfg = tmp_path / "user.cfg"
        cfg.mkdir()                                  # a folder where the file goes
        assert set_telemetry_lines(cfg, True) is False
        assert any(r.levelname == "WARNING" for r in caplog.records)

    def test_every_installed_channel(self, tmp_path):
        from src.utils.user_cfg import set_telemetry_in_installed_channels
        for channel in ("LIVE", "PTU"):
            (tmp_path / channel / "Data.p4k").parent.mkdir()
            (tmp_path / channel / "Data.p4k").write_bytes(b"")
        assert set_telemetry_in_installed_channels(True, tmp_path) == []
        for channel in ("LIVE", "PTU"):
            assert "grpc.client.server.enabled = 1" in (tmp_path / channel / "user.cfg").read_text()
        assert set_telemetry_in_installed_channels(False, tmp_path) == []
        assert (tmp_path / "LIVE" / "user.cfg").read_text() == ""


def test_only_game_actions_names_the_call_that_does_an_action():
    """The service also has a call that does one of the game's actions.
    Smart Citizen sends it only for Safe Citizen's tablet buttons, from
    ``src/utils/game_actions.py``, so no other source may name it."""
    banned = "Trigger" + "GameAction"
    hits = [str(path.relative_to(REPO)).replace("\\", "/") for folder in ("src", "scripts")
            for path in (REPO / folder).rglob("*.py")
            if banned.lower() in path.read_text(encoding="utf-8", errors="replace").lower()]
    assert hits == ["src/utils/game_actions.py"]


def test_game_actions_sends_only_the_two_escape_actions():
    from src.utils import game_actions
    assert game_actions.ALLOWED_ACTIONS == {"v_toggle_qdrive_engagement", "v_power_set_off"}
    with pytest.raises(ValueError):
        game_actions.send_action("v_self_destruct", None)


def test_game_actions_reads_the_answer():
    from src.utils.game_actions import decode_response, encode_request
    from src.utils.sc_telemetry import Message, enc_int, enc_str
    assert Message(encode_request("v_power_set_off")).str_at(1) == "v_power_set_off"
    assert decode_response(enc_int(1, 1)).ok
    answer = decode_response(enc_int(1, 7) + enc_str(2, "menu open"))
    assert (answer.status, answer.message, answer.ok) == ("filtered", "menu open", False)


def test_the_stream_is_the_only_method_named():
    source = (REPO / "src" / "utils" / "sc_telemetry.py").read_text(encoding="utf-8")
    assert re.findall(r'"/sc\.game\.telemetry\.v1\.GameTelemetryService/(\w+)"', source) == [
        "TelemetryStream"]
