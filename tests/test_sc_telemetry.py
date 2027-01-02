"""#636: the game telemetry feed, decoded by field number (``src/utils/sc_telemetry.py``),
the user.cfg lines that turn it on, and the guard that keeps Smart Citizen read-only."""
import re
from dataclasses import replace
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
        + enc_bytes(5, enc_float(1, 36.6)) + enc_float(7, 72.0) + enc_float(8, 1.0)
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

    @pytest.mark.parametrize("systems, on", [
        ((3,), set()),                                  # switched off, the game says that yet
        ((1, 3), {"powerplants", "weapons"}), ((1,), {"powerplants"}), ((), set())])
    def test_a_ship_that_is_switched_off_has_none_for_its_weapons(self, systems, on):
        """All power never read as off (cig-oss/starcitizen-sdk#16)."""
        power = b"".join(enc_int(number, 1) for number in systems)
        ship = decode_frame(enc_bytes(3, enc_bytes(2, enc_str(1, "Ship") + enc_bytes(9, power)))).ship
        assert {name for name, is_on in ship.power if is_on} == on and len(ship.power) == 9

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
        assert player.gravity == pytest.approx(1.0)                      # the game sends G
        assert player.breathable is False and player.outside_temperature == pytest.approx(-40.0)
        assert game.state == "in_game" and game.fps == pytest.approx(60.0)
        assert game.ping_ms == pytest.approx(35.0) and game.server_fps == pytest.approx(30.0)
        assert game.shard == "pub_euw1b_123"

    @pytest.mark.parametrize("sent, shown", [
        (("Stanton System", "Stanton", "MIC-L1 Shallow Frontier Station"),
         ("Stanton", "MIC-L1 Shallow Frontier Station")),
        (("Pyro System", "Pyro", "Ruin Station"), ("Pyro", "Ruin Station")),
        (("Nyx System", "Nyx", "Levski"), ("Nyx", "Levski")),
        (("Sistema Stanton", "Stanton", "Hurston"), ("Stanton", "Hurston")),
        (("Stanton System", "Hurston", "Lorville"), ("Stanton", "Hurston", "Lorville")),
        (("Stanton System",), ("Stanton",)),
        (("Stanton", "Hurston"), ("Stanton", "Hurston")),
        ((), ()),
    ])
    def test_the_star_system_is_named_once(self, sent, shown):
        """The game sends the system, then the star it is named after."""
        places = b"".join(enc_bytes(1, enc_str(2, name)) for name in sent)
        frame = decode_frame(enc_bytes(6, enc_bytes(2, enc_bytes(6, places))))
        assert frame.player.location == shown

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


def _flying(instruments=b"", flight_state=b"", settings=b"", doors=b"", weapons=None):
    """The ship of a frame, each part by its number in the game's schema
    (VehicleState, VehicleFlight, WeaponsFrame)."""
    flight = enc_bytes(1, flight_state) + enc_bytes(2, settings) + enc_bytes(3, instruments)
    vehicle = enc_str(1, "Cutlass Black") + enc_bytes(6, doors) + enc_bytes(8, flight)
    guns = b"" if weapons is None else enc_bytes(4, weapons)
    return decode_frame(enc_bytes(3, enc_bytes(2, vehicle)) + guns).ship


class TestTheFlightTabsReadings:
    """4.1.0: what the tablet's flight tabs show besides, by the game's schema."""

    def test_over_a_planet_a_height_a_climb_and_a_heading(self):
        ship = _flying(enc_float(1, 90.0) + enc_float(6, 1840.0) + enc_float(7, 212.5)
                       + enc_float(8, -3.4) + enc_float(10, 459.0))
        assert ship.altitude_m == pytest.approx(1840.0)
        assert ship.ground_m == pytest.approx(212.5)
        assert ship.vertical_speed == pytest.approx(-3.4)
        assert ship.heading == pytest.approx(99.0)               # never past the full circle

    def test_a_height_of_nothing_is_a_height(self):
        ship = _flying(enc_float(1, 0.5) + enc_float(6, 0.0) + enc_float(7, 0.0))
        assert ship.altitude_m == 0.0 and ship.ground_m == 0.0
        assert ship.vertical_speed == 0.0 and ship.heading == 0.0

    @pytest.mark.parametrize("instruments", [
        enc_float(1, 90.0) + enc_float(7, 3.4028234663852886e38) + enc_float(8, 1.0)
        + enc_float(10, 12.0),
        enc_float(1, 90.0) + enc_float(6, 3.4028234663852886e38) + enc_float(10, 12.0),
    ])
    def test_in_space_there_is_none_of_them(self, instruments):
        # The game sends the largest number there is for a ground it cannot see,
        # and a climb and a heading that stand still.
        ship = _flying(instruments)
        readings = (ship.altitude_m, ship.ground_m, ship.vertical_speed, ship.heading)
        assert readings == (None, None, None, None)
        assert ship.speed == pytest.approx(90.0)

    def test_at_a_station_the_ground_alone(self):
        ship = _flying(enc_float(7, 4.4) + enc_float(10, 12.0))
        assert ship.ground_m == pytest.approx(4.4)
        assert (ship.altitude_m, ship.vertical_speed, ship.heading) == (None, None, None)

    def test_the_ground_of_a_planet_left_behind_is_none(self):
        # Seen in the game: 2 to 6 seconds into a jump it still sends the last one,
        # and no altitude.
        assert _flying(enc_float(1, 130.0) + enc_float(7, 119_804.0)).ground_m is None
        assert _flying(enc_float(6, 497_551.0) + enc_float(7, 119_804.0)).ground_m == 119_804.0

    @pytest.mark.parametrize("odd", [float("nan"), float("inf"), float("-inf")])
    def test_a_number_that_is_none(self, odd):
        """One of them made a page no tablet could read, and could not be drawn."""
        ship = _flying(enc_float(1, odd) + enc_float(3, odd) + enc_float(6, 10.0)
                       + enc_float(7, odd) + enc_float(8, odd) + enc_float(10, odd))
        assert (ship.speed, ship.quantum_fuel, ship.ground_m) == (0.0, None, None)
        assert (ship.altitude_m, ship.vertical_speed, ship.heading) == (10.0, 0.0, 0.0)
        shields = enc_bytes(10, enc_float(1, odd) + enc_floats(2, [odd, 0.5]))
        ship = decode_frame(enc_bytes(3, enc_bytes(2, shields))).ship
        assert ship.shields == 0.0 and ship.shield_faces == pytest.approx((0.0, 0.5))

    @pytest.mark.parametrize("state, name", [
        (1, "retracted"), (2, "deploying"), (3, "deployed"), (4, "retracting")])
    def test_gear_vtol_and_the_ships_other_shape(self, state, name):
        assert _flying(flight_state=enc_int(2, state)).gear == name
        assert _flying(flight_state=enc_int(3, state)).vtol == name
        assert _flying(flight_state=enc_int(4, state)).wings == name

    def test_a_ship_without_them_has_none(self):
        ship = _flying(flight_state=enc_int(1, 1) + enc_int(2, 3))
        assert (ship.gear, ship.vtol, ship.wings) == ("deployed", None, None)

    @pytest.mark.parametrize("doors, opened, locked", [
        (enc_int(1, 1) + enc_int(2, 1), True, False), (enc_int(1, 2) + enc_int(2, 2), False, True),
        (enc_int(1, 1) + enc_int(2, 2), True, True), (enc_int(1, 2) + enc_int(2, 1), False, False),
        (enc_int(1, 2), False, None), (enc_int(2, 2), None, True), (b"", None, None)])
    def test_doors_open_and_doors_locked_are_two_things(self, doors, opened, locked):
        ship = _flying(doors=doors)
        assert (ship.doors_open, ship.doors_locked) == (opened, locked)

    # The flight settings by field number, and the flight computer itself. Each has
    # two flags.
    FLYING = {1: "coupled", 2: "esp", 3: "gravity", 4: "gsafe", 5: "cruise", 7: "limiter",
              8: "proximity", 11: "core"}

    def _assists(self, **sent) -> bytes:
        """Each of them on, with both its flags, but for those *sent* as something else, or
        as None, which are not sent."""
        return b"".join(
            enc_bytes(number, enc_int(1, state[0]) + enc_int(2, state[1]))
            for number, name in self.FLYING.items()
            if (state := sent.get(name, (1, 1))) is not None)

    def test_the_assists(self):
        """As a ship is in a quantum jump (recordings of 5.0). The game reports flying
        coupled, the other way round from what a pilot switches on."""
        ship = _flying(settings=self._assists(
            esp=(1, 0), gsafe=(1, 0), proximity=(1, 0), cruise=(0, 0), gravity=(0, 0))
            + enc_int(19, 1))
        assert dict(ship.switches) == {
            "esp": True, "gravity": False, "gsafe": True, "limiter": True, "proximity": True,
            "cruise": False, "decoupled": False, "night": True}

    @pytest.mark.parametrize("name", [name for name in FLYING.values() if name != "core"])
    @pytest.mark.parametrize("in_effect", [0, 1])
    def test_one_goes_by_the_pilots_switch(self, name, in_effect):
        """And not by whether that is in effect. None is left out while it is off, or it
        cannot be switched back: Decoupled was gone from the page once it was pressed."""
        all_on = {"esp", "gravity", "gsafe", "limiter", "proximity", "cruise"}
        switch = "decoupled" if name == "coupled" else name
        for is_set, lit in ((1, all_on), (0, all_on ^ {switch})):
            switches = dict(_flying(settings=self._assists(**{name: (is_set, in_effect)})).switches)
            assert {one for one, on in switches.items() if on} == lit
            assert switches.keys() == all_on | {"decoupled", "night"}

    def test_what_the_game_does_not_send(self):
        """An assist it no longer has is none to switch. Not to be flying coupled is to be
        decoupled, whichever way the game says so: its button went once before."""
        switches = dict(_flying(settings=self._assists(gravity=None, coupled=None)).switches)
        assert "gravity" not in switches and switches["decoupled"] is True and len(switches) == 7

    def test_both_flags_are_there_for_the_log(self):
        ship = _flying(settings=self._assists(coupled=(0, 1), gsafe=(1, 0), gravity=None))
        flags = {name: flags for name, *flags in ship.flags}
        assert flags["decoupled"] == [False, True] and flags["gsafe"] == [True, False]
        assert flags["esp"] == [True, True] and "gravity" not in flags
        # They say nothing new about the ship: a frame that changes them alone is the same.
        assert ship == replace(ship, flags=())

    def test_a_vehicle_without_a_flight_computer_has_no_assists(self):
        none = {name: (0, 0) for name in self.FLYING.values()}
        assert dict(_flying(settings=self._assists(**none)).switches) == {"night": False}
        # A ship has one, with every assist off too.
        all_off = dict(_flying(settings=self._assists(**{**none, "core": (1, 1)})).switches)
        assert len(all_off) == 8 and [name for name, on in all_off.items() if on] == ["decoupled"]
        assert dict(_flying(settings=enc_int(19, 1)).switches) == {"night": True}

    def test_a_gunner_who_flies_nothing_has_no_assists(self):
        vehicle = enc_bytes(3, enc_bytes(2, enc_str(1, "Cutlass Black")))
        assert decode_frame(vehicle).ship.switches == ()

    def test_the_guns_with_their_settings_and_their_group(self):
        def gun(name, powered, ready):
            return enc_bytes(4, enc_str(1, name) + enc_int(2, powered) + enc_int(3, ready))
        fire = enc_int(3, 1) + enc_int(4, 0) + enc_int(5, 1) + enc_int(6, 0) + enc_int(7, 1) \
            + enc_int(8, 1)
        ship = _flying(weapons=enc_bytes(1, fire) + enc_str(3, "All Weapons")
                       + gun("KLWE_LaserRepeater_S3_902296844062", 1, 1)
                       + gun("Badger Repeater", 1, 0))
        assert ship.guns == (st.Gun("KLWE_LaserRepeater_S3_902296844062", True, True),
                             st.Gun("Badger Repeater", True, False))
        assert ship.gun_group == "All Weapons"
        assert dict(ship.switches) == {
            "night": False, "precision": True, "staggered": False, "lag": True, "single": False,
            "fade": True, "gimbals": True}

    def test_a_ship_without_guns_has_nothing_of_theirs_to_set(self):
        ship = _flying(weapons=enc_bytes(1, enc_int(8, 1)) + enc_bytes(5, enc_int(1, 1)))
        assert ship.guns == () and dict(ship.switches) == {"night": False}

    @pytest.mark.parametrize("sent, read", [
        ("KLWE_LaserRepeater_S3_902296844062", "Laser Repeater S3"),
        ("BEHR_BallisticCannon_S3_902296844070", "Ballistic Cannon S3"),
        ("CF-227 Badger Laser Repeater", "CF-227 Badger Laser Repeater"),
        ("behr_ballisticcannon_s4", "behr ballisticcannon s4"),  # its maker is not told apart
        ("GATS_BallisticGatling_Mounted_S1", "Ballistic Gatling Mounted S1"),
        ("BEHR_12345678", "BEHR"), ("12345678", "12345678"), ("_", "_"), ("", "")])
    def test_a_guns_name_as_a_player_reads_it(self, sent, read):
        assert st.gun_name(sent) == read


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


def test_only_game_actions_and_game_controls_name_the_call_that_does_an_action():
    """The service also has a call that does one of the game's actions.
    Smart Citizen sends it only for Safe Citizen's tablet buttons, from
    ``src/utils/game_actions.py`` (5.0.0), and for a press on the Controls
    tab, from ``src/utils/game_controls.py`` (4.1.0), so no other source may
    name it."""
    banned = "Trigger" + "GameAction"
    hits = [str(path.relative_to(REPO)).replace("\\", "/") for folder in ("src", "scripts")
            for path in (REPO / folder).rglob("*.py")
            if banned.lower() in path.read_text(encoding="utf-8", errors="replace").lower()]
    assert sorted(hits) == ["src/utils/game_actions.py", "src/utils/game_controls.py"]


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


def test_the_stream_is_the_only_method_the_reader_names():
    """The service also has a call that does one of the game's own actions.
    ``game_controls.py`` makes it for a press on the Controls tab (4.1.0) and
    ``game_actions.py`` for Safe Citizen's tablet buttons (5.0.0); no other
    source names it."""
    source = (REPO / "src" / "utils" / "sc_telemetry.py").read_text(encoding="utf-8")
    assert re.findall(r'"/sc\.game\.telemetry\.v1\.GameTelemetryService/(\w+)"', source) == [
        "TelemetryStream"]
