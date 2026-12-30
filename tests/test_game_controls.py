"""4.1.0: the game controls, the one thing Smart Citizen sends Star Citizen.

``src/utils/game_controls.py`` (what can be sent, and how the ship stands), the
drawer's Controls tab (``src/gui/sco_controls.py``), the reader that makes the
call, the window between them and the two switches on the Overlay tab. The
cockpit's pages, in the drawer and on a tablet, press the same controls and more:
``tests/test_sco_cockpit.py``.

``TestWhatCanBeSent`` holds it to what Legal says: these 130 actions and no
others, asked for in one place, for a press and for nothing else. The rest
runs on the real pieces, against ``fake_game.FakeGame``: a real gRPC server on
this PC that asks for the passphrase and flies a ship.
"""
import ast
import heapq
import itertools
import json
import logging
import os
import random
import re
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import MagicMock

import grpc
import pytest
from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRect, Qt
from PyQt6.QtGui import QFont, QFontMetrics, QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QPushButton, QWidget

from src.gui import sco_controls, sco_detach, sco_overlay
from src.gui.main_window import MainWindow
from src.gui.overlay_tab import CONTROLS_SWITCH, OverlayTab
from src.gui.sco_controls import (
    CHANGE_WAIT_S, REPEAT_S, REST_WAIT_S, TOGGLED_S, ControlsSection, TileLayout,
)
from src.gui.sco_overlay import CONTROLS_TAB, SECTION_ICONS, BlueprintDrawer, OverlayColors
from src.gui.sco_telemetry import STATUS_LIVE, STATUS_OFF, STATUS_WAITING
from src.gui.workers import GameTelemetryWorker
from src.utils import game_controls, i18n, sc_telemetry, user_cfg
from src.utils.game_controls import (
    ACTIONS, ACTIONS_OPTION, AND_THEN, CIG_BUGS, EMOTES, FRAME_LATE_S, GEAR_SHIPS, MODES,
    NO_CONTROL, OFF, STATED, TOGGLED, ControlState, actions_off, control_request, control_state,
    modes_of, needed_mode, on_foot, read_answer, shown_readings,
)
from src.utils.game_profile import PROFILE_ATTRIBUTES
from src.utils.i18n import tr
from src.utils.json_settings import JsonSettings
from src.utils.sc_telemetry import (
    PASTED_SOURCE, POWER_SYSTEMS, TELEMETRY_ATTRIBUTE, Message, PlayerState, ShipState,
    TelemetrySnapshot, enc_int, enc_str, wire_fields,
)
from src.utils.settings import AppSettings
from tests.event_loop import pump_until
from tests.fake_game import FakeGame
from tests.test_sco_press_pin import _native

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parent.parent
LANGUAGES = sorted(path.parent.name for path in (REPO / "languages").glob("*/ui.json"))

# Everything Smart Citizen can ask the game for, typed out again: a control
# added to game_controls.py, or changed there, has to be put in here too, on
# purpose, and in docs/LEGAL.md.
THE_LIST = {
    ("mode", "scm"): "v_master_mode_set_scm",
    ("mode", "nav"): "v_master_mode_set_nav",
    ("gear", "up"): "v_retract_landing_system",
    ("gear", "down"): "v_deploy_landing_system",
    ("lights", "off"): "v_lights_off",
    ("lights", "on"): "v_lights_on",
    ("operator", "combat"): "v_set_guns_mode",
    ("operator", "scanning"): "v_set_scan_mode",
    ("operator", "quantum"): "v_set_quantum_mode",
    ("operator", "mining"): "v_set_mining_mode",
    ("operator", "salvage"): "v_set_salvage_mode",
    ("operator", "refuel"): "v_set_refuel_mode",
    ("operator", "flight"): "v_set_flight_mode",
    ("power", "off"): "v_power_set_off",
    ("power", "on"): "v_power_set_on",
    ("weapons", "off"): "v_power_set_weapons_off",
    ("weapons", "on"): "v_power_set_weapons_on",
    ("engines", "off"): "v_power_set_thrusters_off",
    ("engines", "on"): "v_power_set_thrusters_on",
    ("shields", "off"): "v_power_set_shields_off",
    ("shields", "on"): "v_power_set_shields_on",
    ("mining", "modes"): "v_toggle_mining_laser_type",
    ("mining_module", "1"): "v_mining_use_consumable1",
    ("mining_module", "2"): "v_mining_use_consumable2",
    ("mining_module", "3"): "v_mining_use_consumable3",
    ("salvage_focus", "all"): "v_salvage_focus_all_heads",
    ("salvage_focus", "left"): "v_salvage_focus_left",
    ("salvage_focus", "right"): "v_salvage_focus_right",
    ("salvage_focus", "fracture"): "v_salvage_focus_fracture",
    ("salvage_focus", "disintegrate"): "v_salvage_focus_disintegrate",
    ("salvage_modifier", "focused"): "v_salvage_cycle_modifiers_focused",
    ("salvage_modifier", "left"): "v_salvage_cycle_modifiers_left",
    ("salvage_modifier", "right"): "v_salvage_cycle_modifiers_right",
    ("salvage_modifier", "structural"): "v_salvage_cycle_modifiers_structural",
    ("salvage_gimbal", "switch"): "v_salvage_toggle_gimbal_mode",
    ("salvage_gimbal", "reset"): "v_salvage_reset_gimbal",
    ("salvage_spacing", "less"): "v_salvage_decrease_beam_spacing",
    ("salvage_spacing", "more"): "v_salvage_increase_beam_spacing",
    ("salvage_axis", "switch"): "v_salvage_toggle_beam_spacing_axis",
    ("foot", "visor"): "visor_wipe",
    ("foot", "helmet"): "toggleEquipHelmet",
    ("foot", "flashlight"): "toggle_flashlight",
    ("foot", "inventory"): "pc_pit_inventory",
    ("foot", "mobiglas"): "mobiglas",
    ("foot", "starmap"): "v_starmap",
    ("emote", "agree"): "emote_agree",
    ("emote", "angry"): "emote_angry",
    ("emote", "atease"): "emote_atease",
    ("emote", "attention"): "emote_attention",
    ("emote", "blah"): "emote_blah",
    ("emote", "bored"): "emote_bored",
    ("emote", "bow"): "emote_bow",
    ("emote", "burp"): "emote_burp",
    ("emote", "cheer"): "emote_cheer",
    ("emote", "chicken"): "emote_chicken",
    ("emote", "clap"): "emote_clap",
    ("emote", "come"): "emote_come",
    ("emote", "cry"): "emote_cry",
    ("emote", "dance"): "emote_dance",
    ("emote", "disagree"): "emote_disagree",
    ("emote", "failure"): "emote_failure",
    ("emote", "flex"): "emote_flex",
    ("emote", "flirt"): "emote_flirt",
    ("emote", "gasp"): "emote_gasp",
    ("emote", "gloat"): "emote_gloat",
    ("emote", "greet"): "emote_greet",
    ("emote", "laugh"): "emote_laugh",
    ("emote", "launch"): "emote_launch",
    ("emote", "point"): "emote_point",
    ("emote", "rude"): "emote_rude",
    ("emote", "salute"): "emote_salute",
    ("emote", "sit"): "emote_sit",
    ("emote", "sleep"): "emote_sleep",
    ("emote", "smell"): "emote_smell",
    ("emote", "taunt"): "emote_taunt",
    ("emote", "threaten"): "emote_threaten",
    ("emote", "wait"): "emote_wait",
    ("emote", "wave"): "emote_wave",
    ("emote", "whistle"): "emote_whistle",
    ("vtol", "off"): "v_vtol_off",
    ("vtol", "on"): "v_vtol_on",
    ("wings", "off"): "v_transform_retract",
    ("wings", "on"): "v_transform_deploy",
    ("doors", "off"): "v_close_all_doors",
    ("doors", "on"): "v_open_all_doors",
    ("locks", "off"): "v_unlock_all_doors",
    ("locks", "on"): "v_lock_all_doors",
    ("limiter", "off"): "v_ifcs_speed_limiter_off",
    ("limiter", "on"): "v_ifcs_speed_limiter_on",
    ("gimbals", "off"): "v_weapon_gimbals_state_set_unlocked",
    ("gimbals", "on"): "v_weapon_gimbals_state_set_locked",
    ("staggered", "off"): "v_weapon_staggered_fire_off",
    ("staggered", "on"): "v_weapon_staggered_fire_on",
    ("precision", "off"): "v_weapon_pip_prec_line_off",
    ("precision", "on"): "v_weapon_pip_prec_line_on",
    ("fade", "off"): "v_weapon_pip_fade_off",
    ("fade", "on"): "v_weapon_pip_fade_on",
    ("lag", "off"): "v_weapon_pip_set_lead",
    ("lag", "on"): "v_weapon_pip_set_lag",
    ("single", "off"): "v_weapon_pip_combination_type_set_combined_weapon_group",
    ("single", "on"): "v_weapon_pip_combination_type_set_single",
    ("gsafe", "off"): "v_ifcs_gsafe_off",
    ("gsafe", "on"): "v_ifcs_gsafe_on",
    ("esp", "off"): "v_ifcs_toggle_esp",
    ("esp", "on"): "v_ifcs_toggle_esp",
    ("gravity", "off"): "v_ifcs_gravity_compensation_off",
    ("gravity", "on"): "v_ifcs_gravity_compensation_on",
    ("proximity", "off"): "v_ifcs_proximity_assist_toggle",
    ("proximity", "on"): "v_ifcs_proximity_assist_toggle",
    ("decoupled", "off"): "v_ifcs_vector_decoupling_toggle",
    ("decoupled", "on"): "v_ifcs_vector_decoupling_toggle",
    ("cruise", "off"): "v_ifcs_throttle_set_normal",
    ("cruise", "on"): "v_ifcs_throttle_set_sticky",
    ("night", "off"): "v_light_amplification_off",
    ("night", "on"): "v_light_amplification_on",
    ("ship", "landing"): "v_atc_request",
    ("ship", "dock"): "v_toggle_docking_request",
    ("ship", "ping"): "v_invoke_ping",
    ("ship", "hail"): "v_target_hail",
    ("ship", "engage"): "v_toggle_qdrive_engagement",
    ("ship", "ports"): "v_toggle_all_portlocks",
    ("scan", "scan"): "v_scanning_trigger_scan",
    ("scan", "narrower"): "v_inc_scan_focus_level",         # more focus
    ("scan", "wider"): "v_dec_scan_focus_level",
    ("limit", "less"): "v_ifcs_speed_limiter_down",
    ("limit", "more"): "v_ifcs_speed_limiter_up",
}
# How long the game wants a key held for these, in milliseconds. It holds no other.
HELD = {("ship", "ping"): 1000, ("scan", "scan"): 3000,
        ("limit", "less"): 300, ("limit", "more"): 300}
# The game takes these too, and Smart Citizen never asks for them.
NEVER = {"v_eject", "v_self_destruct", "v_emergency_exit", "v_jettison_volatile_cargo"}

# A ship with everything on but its gravity, as many a small one is.
ALL_ON = tuple((name, name != "gravity_generators") for name in POWER_SYSTEMS)
ALL_OFF = tuple((name, False) for name in POWER_SYSTEMS)
SHIP = ShipState(name="Cutlass Black", master_mode="scm", master_spooled=True, gear="retracted",
                 lights_on=False, power=ALL_ON)
PLAYER = PlayerState(operator_mode="combat", locomotion="seated")
WALKING = PlayerState(locomotion="on_foot")


def powered(**systems) -> tuple:
    """ALL_ON with some of its systems switched."""
    return tuple((name, systems.get(name, on)) for name, on in ALL_ON)


def doing(mode) -> PlayerState:
    return replace(PLAYER, operator_mode=mode)


@pytest.fixture
def settings(tmp_profile):
    """Settings of this test's own (conftest's ``tmp_profile``)."""
    return AppSettings


# -- what can be sent, and what sends it ------------------------------------------

def _sources():
    for folder in ("src", "scripts"):
        for path in sorted((REPO / folder).rglob("*.py")):
            yield path.relative_to(REPO).as_posix(), path.read_text(encoding="utf-8")


def _parents(tree) -> dict:
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def _where(node, parents) -> str:
    """The class and function *node* sits in."""
    names = []
    while node is not None:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.append(node.name)
        node = parents.get(node)
    return ".".join(reversed(names))


def _uses(name: str) -> list:
    """Where the app's code uses *name*: called, connected, handed on or named
    in a string. Not where it is defined, imported or set."""
    found = []
    for path, source in _sources():
        if name not in source:
            continue
        tree = ast.parse(source)
        parents = _parents(tree)
        for node in ast.walk(tree):
            used = ((isinstance(node, ast.Attribute) and node.attr == name)
                    or (isinstance(node, ast.Name) and node.id == name)
                    or (isinstance(node, ast.Constant) and node.value == name))
            if used and not isinstance(getattr(node, "ctx", None), ast.Store):
                found.append((path, _where(node, parents)))
    return found


class TestWhatCanBeSent:
    def test_these_actions_and_no_others(self):
        sent = {(control, choice): action for control, choices in ACTIONS.items()
                for choice, action in choices.items()}
        assert sent == THE_LIST
        assert not NEVER & set(sent.values())
        assert {choice for control, choice in THE_LIST if control == "emote"} == set(EMOTES)

    @pytest.mark.parametrize("press, action", THE_LIST.items(), ids=lambda v: str(v))
    def test_a_request_is_the_actions_name_and_no_more(self, press, action):
        """Field 2 holds the key down, for the few the game wants held."""
        request = control_request(*press)
        assert [number for number, _kind, _value in wire_fields(request)] == (
            [1, 2] if press in HELD else [1])
        assert Message(request).str_at(1) == action
        assert (Message(request).int_at(2) or 0) == HELD.get(press, 0)

    @pytest.mark.parametrize("press", [
        ("v_eject", ""), ("gear", "v_deploy_landing_system"), ("gear", "on"), ("", ""),
        ("v_deploy_landing_system", "down"), ("weapons", "fire"), ("mode", "SCM"),
        ("mining", "jettison"), ("mining", "fire"), ("emote", "emote_wave"),
    ])
    def test_nothing_else_can_be_asked_for(self, press):
        """A request is made from a control and a choice, never from the name
        of an action."""
        with pytest.raises(KeyError):
            control_request(*press)

    def test_one_module_names_the_call(self):
        """game_controls.py makes the call for the Controls tab, and in 5.0.0
        game_actions.py for Safe Citizen's two tablet buttons."""
        assert [path for path, source in _sources() if "triggergameaction" in source.lower()] == [
            "src/utils/game_actions.py", "src/utils/game_controls.py"]
        assert re.findall(r'"/sc\.game\.telemetry\.v1\.GameTelemetryService/(\w+)"',
                          Path(game_controls.__file__).read_text(encoding="utf-8")) == [
            "TriggerGameAction"]

    def test_one_way_from_a_press_to_the_game(self):
        """Each step has one caller: the tab's button, the overlay, the
        window (which asks for Enable game controls), the reader, the call.
        The reader asks again only for a press it was handed, or for the rest of one."""
        assert _uses("CONTROL_METHOD") == [("src/utils/game_controls.py", "press_control")]
        assert _uses("press_control") == [
            ("src/gui/main_window.py", "MainWindow._press_game_control"),
            ("src/gui/workers.py", "GameTelemetryWorker._ask_the_game")]
        assert sorted(set(_uses("_ask_the_game"))) == [
            ("src/gui/workers.py", "GameTelemetryWorker._ask_for_the_rest"),
            ("src/gui/workers.py", "GameTelemetryWorker._on_control_answer"),
            ("src/gui/workers.py", "GameTelemetryWorker.press_control")]
        assert set(_uses("_ask_for_the_rest")) == {
            ("src/gui/workers.py", "GameTelemetryWorker._on_control_answer"),
            ("src/gui/workers.py", "GameTelemetryWorker._ask_for_the_rest")}
        [(path, wired)] = _uses("_press_game_control")
        assert path == "src/gui/main_window.py"
        assert sorted(set(_uses("control_pressed"))) == [
            ("src/gui/main_window.py", wired),
            ("src/gui/sco_controls.py", "ControlsSection.press"),
            ("src/gui/sco_overlay.py", "BlueprintDrawer.__init__"),
            ("src/gui/sco_overlay.py", "ScoOverlay.__init__"),
            ("src/gui/sco_overlay.py", "ScoOverlay._send_press")]

    def test_only_a_press_of_a_button_is_a_press(self):
        """CIG's terms want each action started by the player, and never by a
        display that updates."""
        source = Path(sco_controls.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        parents = _parents(tree)
        presses = [node for node in ast.walk(tree)
                   if isinstance(node, ast.Attribute) and node.attr == "press"]
        assert len(presses) == 1
        node = presses[0]
        while not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                   and node.func.attr == "connect"):
            node = parents[node]
        assert ast.unparse(node.func) == "button.pressed.connect"

    def test_a_page_of_the_cockpit_presses_nothing_by_itself(self):
        """Its keys and a tablet's tap press the tab's controls, and nothing
        else in the app does."""
        presses = []
        for path, source in _sources():
            tree = ast.parse(source)
            parents = _parents(tree)
            presses += [(path, _where(node, parents)) for node in ast.walk(tree)
                        if isinstance(node, ast.Attribute) and node.attr == "press"]
        assert presses == [("src/gui/sco_controls.py", "ControlsSection._button"),
                           ("src/gui/sco_overlay.py", "BlueprintDrawer._on_page_pressed"),
                           ("src/gui/sco_tablet.py", "TabletView._take_press")]
        assert _uses("_on_page_pressed") == [
            ("src/gui/sco_overlay.py", "BlueprintDrawer.__init__")]
        assert _uses("_take_press") == [("src/gui/sco_tablet.py", "TabletView._take_action")]
        assert sorted(set(_uses("key_pressed"))) == [
            ("src/gui/sco_cockpit_page.py", "Canvas.mousePressEvent"),
            ("src/gui/sco_cockpit_page.py", "CockpitPage.__init__")]


# -- how the game answers ------------------------------------------------------------

class FakeCall:
    """A finished gRPC call: a status number and the game's words, the bytes
    as they came, or an error."""

    def __init__(self, status=None, words="", raw=None, error=None):
        self._reply = raw if raw is not None else enc_int(1, status or 0) + enc_str(2, words)
        self._error = error

    def result(self):
        if self._error is not None:
            raise self._error
        return self._reply


class FakeRpcError(Exception):
    def __init__(self, name):
        super().__init__(name)
        self._name = name

    def code(self):
        return SimpleNamespace(name=self._name)


class TestTheAnswer:
    @pytest.mark.parametrize("status, took, taking, not_now, says", [
        (1, True, None, False, "OK"),
        (2, False, None, False, "UNKNOWN_ACTION"),
        (3, False, True, True, "MAP_INACTIVE"),     # it looked at it, so it takes controls
        (4, True, None, False, "RATE_LIMITED"),     # the same one just before is being done
        (5, False, None, False, "FAILED"),
        (6, False, None, False, "HOLD_NOT_ALLOWED"),
        (7, False, True, True, "FILTERED"),
        (0, False, None, False, "UNSPECIFIED"),
        (99, False, None, False, "99"),             # one a later version adds
    ])
    def test_each_status(self, status, took, taking, not_now, says):
        assert read_answer(FakeCall(status)) == game_controls.Answer(took, taking, says, not_now)
        # Of a control that has a reading the same one again is asked for once more.
        again = game_controls.Answer(False, True, says, True) if status == 4 else read_answer(
            FakeCall(status))
        assert read_answer(FakeCall(status), stated=True) == again

    def test_the_games_own_words_go_in_the_log_on_one_line_and_cut(self):
        assert read_answer(FakeCall(5, "no\n such\tthing")).detail == "FAILED (no such thing)"
        assert len(read_answer(FakeCall(5, "x" * 5000)).detail) < 250

    @pytest.mark.parametrize("code, taking", [
        ("PERMISSION_DENIED", False), ("FAILED_PRECONDITION", False), ("UNIMPLEMENTED", False),
        ("UNAVAILABLE", None), ("DEADLINE_EXCEEDED", None), ("CANCELLED", None),
        ("UNAUTHENTICATED", None),
    ])
    def test_a_call_that_failed(self, code, taking):
        answer = read_answer(FakeCall(error=FakeRpcError(code)))
        assert (answer.took, answer.taking, answer.detail) == (False, taking, code)

    def test_a_call_cut_off_or_an_answer_nobody_can_read(self):
        assert read_answer(FakeCall(error=grpc.FutureCancelledError())) == (
            game_controls.Answer(False, None, "FutureCancelledError"))
        garbled = read_answer(FakeCall(raw=b"\xff\xff\xff"))
        assert not garbled.took and garbled.taking is None and "could not be read" in garbled.detail


def _profile(channel_dir, **values):
    """A game profile with these options, as the game saves one."""
    path = Path(channel_dir) / PROFILE_ATTRIBUTES
    path.parent.mkdir(parents=True)
    options = "".join(f' <Attr name="{name}" value="{value}"/>\n' for name, value in values.items())
    path.write_text(f'<Attributes Version="1">\n{options}</Attributes>\n', encoding="utf-8")


class TestTheGamesOwnOption:
    """Game Telemetry Actions, which the game asks for too. What it answers
    while that is off is written nowhere, so its profile says."""

    @pytest.mark.parametrize("values, off", [
        ({ACTIONS_OPTION: "1", TELEMETRY_ATTRIBUTE: "a phrase"}, False),
        ({ACTIONS_OPTION: "0", TELEMETRY_ATTRIBUTE: "a phrase"}, True),
        # An option nobody changed is left out, and this one starts off.
        ({TELEMETRY_ATTRIBUTE: "a phrase"}, True),
        # Telemetry was never on here: nothing to go by.
        ({"Other": "1"}, False),
    ])
    def test_as_the_profile_has_it(self, tmp_path, values, off):
        _profile(tmp_path, **values)
        assert actions_off(tmp_path) is off

    def test_no_profile_says_nothing(self, tmp_path):
        assert actions_off(tmp_path) is False

    def test_the_channel_whose_passphrase_the_game_took(self, settings, tmp_profile):
        install = tmp_profile / "StarCitizen"
        _profile(install / "LIVE", **{TELEMETRY_ATTRIBUTE: "one", ACTIONS_OPTION: "1"})
        _profile(install / "PTU", **{TELEMETRY_ATTRIBUTE: "two"})
        assert not MainWindow._game_actions_off("LIVE")
        assert MainWindow._game_actions_off("PTU")
        # A pasted one, or none: the open channel's.
        assert not MainWindow._game_actions_off(PASTED_SOURCE)
        assert not MainWindow._game_actions_off("")
        settings.set_active_channel("PTU")
        assert MainWindow._game_actions_off(PASTED_SOURCE) and MainWindow._game_actions_off("")

    def test_no_install_says_nothing(self, monkeypatch):
        monkeypatch.setattr(AppSettings, "get_sc_install_root", staticmethod(lambda: ""))
        assert not MainWindow._game_actions_off("LIVE")


# -- how the ship stands -------------------------------------------------------------

class TestHowTheShipStands:
    @pytest.mark.parametrize("ship", [
        {}, {"quantum_state": "traveling"}, {"power": (("engines", False),)}])
    def test_an_assist_can_be_set_whatever_the_ship_does(self, ship):
        """In a jump and without engines ESP does nothing, and is set all the same."""
        for on in (True, False):
            stands = control_state("esp", ShipState(switches=(("esp", on),), **ship), None)
            assert stands == ControlState("on" if on else "off")
        assert control_state("esp", ShipState(**ship), None) == NO_CONTROL

    @pytest.mark.parametrize("ship, state", [
        ({}, ControlState("scm")),
        ({"master_mode": "nav"}, ControlState("nav")),
        ({"master_mode": "nav", "master_spooled": False}, ControlState("nav")),     # on its way
        ({"master_mode": None}, ControlState("")),              # in none the tab knows
        ({"master_mode": None, "master_spooled": None}, NO_CONTROL),
    ])
    def test_master_mode(self, ship, state):
        assert control_state("mode", replace(SHIP, **ship), PLAYER) == state

    @pytest.mark.parametrize("gear, state", [
        ("retracted", ControlState("up")), ("deployed", ControlState("down")),
        ("deploying", ControlState("down")), ("retracting", ControlState("up")),
        (None, NO_CONTROL),
    ])
    def test_landing_gear(self, gear, state):
        assert control_state("gear", replace(SHIP, gear=gear), PLAYER) == state

    @pytest.mark.parametrize("lights, state", [
        (True, ControlState("on")), (False, ControlState("off")), (None, NO_CONTROL)])
    def test_headlights(self, lights, state):
        assert control_state("lights", replace(SHIP, lights_on=lights), PLAYER) == state

    @pytest.mark.parametrize("mode, choice", [
        *((choice, choice) for choice in ACTIONS["operator"]), ("missile", ""), (None, "")])
    def test_operator_mode(self, mode, choice):
        assert control_state("operator", SHIP, doing(mode)) == ControlState(choice)
        assert control_state("operator", SHIP, None) == ControlState("")

    @pytest.mark.parametrize("power, all_of_it, each", [
        (ALL_ON, "on", ("on", "on", "on")),
        (powered(weapons=False), "on", ("off", "on", "on")),
        # The three off by themselves are not all of the ship's power.
        (powered(weapons=False, engines=False, shield_generators=False, shield_emitters=False),
         "on", ("off", "off", "off")),
        # A ship as it is claimed, before it is started.
        (tuple((name, name in ("powerplants", "coolers", "life_support"))
               for name in POWER_SYSTEMS), "off", ("off", "off", "off")),
        (ALL_OFF, "off", ("off", "off", "off")),
    ])
    def test_power(self, power, all_of_it, each):
        """All is on for as long as the ship runs, its sensors at least."""
        ship = replace(SHIP, power=power)
        assert control_state("power", ship, PLAYER) == ControlState(all_of_it)
        assert tuple(control_state(c, ship, PLAYER).choice
                     for c in ("weapons", "engines", "shields")) == each

    def test_a_ship_that_sends_no_power(self):
        for control in ("power", "weapons", "engines", "shields"):
            assert control_state(control, replace(SHIP, power=()), PLAYER) == NO_CONTROL

    @pytest.mark.parametrize("ship, player, foot", [
        (None, WALKING, True), (None, PlayerState(locomotion="eva"), True),
        (SHIP, PLAYER, False), (SHIP, None, False), (None, None, False),
        (SHIP, WALKING, True),                      # just out: the ship's last frame is still here
        (None, PlayerState(locomotion="seated"), True),                 # on a bench
        (None, PlayerState(), True), (SHIP, PlayerState(), False),      # the feed does not say
    ])
    def test_on_foot(self, ship, player, foot):
        assert on_foot(ship, player) is foot

    @pytest.mark.parametrize("choice, in_scm, in_nav", [
        ("combat", "", "scm"), ("quantum", "nav", ""), ("mining", "", ""), ("salvage", "", ""),
        ("scanning", "", ""), ("refuel", "", ""),
    ])
    def test_the_master_mode_an_operator_mode_needs(self, choice, in_scm, in_nav):
        assert needed_mode("operator", choice, "scm") == in_scm
        assert needed_mode("operator", choice, "nav") == in_nav
        assert needed_mode("operator", choice, "") == ""        # a ship without master modes

    @pytest.mark.parametrize("class_name, gear", [
        ("MISC_Prospector", {"mining"}), ("MISC_Prospector_Collector_Indust", {"mining"}),
        ("ARGO_MOLE", {"mining"}), ("DRAK_Golem", {"mining"}),
        ("DRAK_Golem_OX", {"salvage"}),                 # the hauler: a tractor beam and no laser
        ("DRAK_Vulture", {"salvage"}), ("DRAK_Cutlass_Black", {"salvage"}),
        ("MISC_Starfarer_Gemini", {"refuel"}), ("MISC_Starlite", {"refuel"}),
        ("AEGS_Gladius", set()),
        ("GAMA_Hyun_902296844062", {"mining", "salvage"}),              # it has no picture
        ("NEWM_Ship", {"mining", "salvage"}), ("", {"mining", "salvage"})])
    def test_a_mode_is_for_a_ship_with_the_gear(self, class_name, gear):
        """The game says OK to Refuel in a fighter, and nothing comes of it. A new ship may
        well mine or salvage, but not refuel others."""
        ship = replace(SHIP, class_name=class_name)
        there = {"combat", "scanning", "quantum"} | gear
        assert modes_of(ship) == tuple(mode for mode in MODES if mode in there)
        # The one it is in is there, whatever the app knows of the ship.
        assert set(modes_of(ship, "mining")) == there | {"mining"}

    def test_every_ship_with_a_picture_was_looked_up(self):
        """One that has a picture and is on no list has no button for these modes. So a ship
        that comes with a new picture has to be looked up in the game's data: it goes on a
        list when the loadout in its DataForge record has a Controller_Mining, a
        Controller_Salvage or a refuelling arm. Then the number here is right again."""
        pictures = {path.stem for path in (REPO / "assets/ship_tops").glob("*.webp")}
        assert len(pictures) == 200
        assert set(GEAR_SHIPS) < set(MODES)
        assert {name for names in GEAR_SHIPS.values() for name in names} - pictures == {
            "gama_hyun"}                                # which has none yet
        for names in GEAR_SHIPS.values():
            assert list(names) == sorted(set(names))

    def test_the_shields_stay_off_in_nav(self):
        """The game keeps their power off there."""
        assert needed_mode("shields", "on", "nav") == "scm"
        for control, choice in (("shields", "off"), ("weapons", "on"), ("power", "on"),
                                ("gear", "down")):
            assert needed_mode(control, choice, "nav") == ""
        assert needed_mode("shields", "on", "scm") == needed_mode("shields", "on", "") == ""

    def test_what_changes_the_tab(self):
        """A frame that changes nothing it shows is no reason to hurry."""
        same = shown_readings(SHIP, PLAYER)
        assert shown_readings(replace(SHIP, speed=300.0, shields=0.4),
                              replace(PLAYER, wallet=5)) == same
        for ship, player in (
                (replace(SHIP, gear="deploying"), PLAYER), (replace(SHIP, lights_on=True), PLAYER),
                (replace(SHIP, master_mode="nav"), PLAYER), (SHIP, doing("mining")),
                (replace(SHIP, power=powered(weapons=False)), PLAYER), (SHIP, WALKING),
                (None, WALKING), (None, None)):
            assert shown_readings(ship, player) != same


# -- the reader, against a game -------------------------------------------------------

@pytest.fixture
def game():
    game = FakeGame()
    game.start()
    yield game
    game.stop()


class Reading:
    """The app's own reader on *game*, and what it said."""

    def __init__(self, game, off=lambda source: False):
        self.asked, self.answers, self.status, self.snapshot = [], [], None, None

        def actions_off(source):
            self.asked.append(source)
            return off(source)

        self.worker = GameTelemetryWorker(
            address=f"127.0.0.1:{game.port}", passphrases=lambda: [("PTU", game.passphrase)],
            actions_off=actions_off)
        self.worker.control_answered.connect(lambda *answer: self.answers.append(answer))
        self.worker.status_changed.connect(lambda status: setattr(self, "status", status))
        self.worker.state_changed.connect(lambda snapshot: setattr(self, "snapshot", snapshot))

    def live(self):
        self.worker.start()
        assert pump_until(lambda: self.snapshot is not None and self.snapshot.ship is not None)
        assert self.status == STATUS_LIVE
        return self

    def press(self, control, choice):
        """Press it, and the game's answer."""
        before = len(self.answers)
        self.worker.press_control(control, choice)
        assert pump_until(lambda: len(self.answers) > before)
        return self.answers[-1]

    def stop(self):
        self.worker.stop()
        assert self.worker.wait(5000)
        # What it still had queued, while there is someone to hear it: the
        # collector may run on one of gRPC's threads, and a queued call to
        # what it cleared took the whole run down (an access violation).
        QCoreApplication.processEvents()


@pytest.fixture
def reading(qapp, game):
    reading = Reading(game)
    yield reading
    reading.stop()


class Steady(random.Random):
    """No chance in it: everything takes its longest, and the game is ready."""

    def random(self):
        return 0.99


class Played:
    """The tab, the reader's part of a press and the stand-in's ship by one clock, with no
    thread. How long a request, its answer and a frame are on their way is drawn from *rng*,
    and so is whether the game is ready, whether the ship starts its engines at once, and how
    long each of its systems takes to go on or off."""

    metadata, flips = (), ("decoupled",)

    def __init__(self, tab, rng):
        self.tab, self.rng, self.todo, self.count = tab, rng, [], itertools.count()
        self.game, self.meant = FakeGame(), FakeGame()      # and as the player wants it
        self.lag, self.gaps = rng.choice((0.05, 0.1, 0.4)), (0.03, 0.15, 0.25, 0.45, 1.0, 3.0)
        if rng.random() < 0.3:
            self.game.starting, self.lag, self.gaps = rng.choice((1, 2, 9)), 0.05, self.gaps[2:]
        self.refused, self.done, self.free_at, self.presses = [], {}, 0.0, []
        self.steps = (0, 0, 0.4, 0.8)
        self.way = (0.01, 0.15)                             # to the game, and as long back
        self.excused = bool(self.game.starting)             # a line can be deserved
        self.guns = "on"                                    # how they are to be, if one can tell
        self.answers: list = []                             # to the first requests, else drawn
        self.worker = GameTelemetryWorker(clock=lambda: tab.now)
        self.worker._stream, self.worker._later = self, self.at
        self.worker.control_answered.connect(tab.answered)
        tab.control_pressed.connect(self.worker.press_control)
        tab._refused = lambda *press: self.refused.append(press)
        for game in (self.game, self.meant) if rng.random() < 0.5 else ():
            game.do("v_power_set_off")
            self.guns = ""
        self.power = dict(self.ship().power)                # as the feed has it, and will
        self.power_next = {system: (on, 0) for system, on in self.power.items()}
        self.frame(self.ship())

    # -- time

    def at(self, seconds, what, *args) -> None:
        heapq.heappush(self.todo, (self.tab.now + seconds, next(self.count), what, args))

    def run(self, seconds) -> None:
        until = self.tab.now + seconds
        while self.tab.now < until:                         # there is a frame all the time
            step = min(self.tab.now + 0.1, until)
            while self.todo and self.todo[0][0] <= step:
                self.tab.now, _n, what, args = heapq.heappop(self.todo)
                what(*args)
            self.tab.now = step
            self.worker._see(self.seen, PLAYER)

    # -- the way to the game and back, in the place of the feed's connection

    channel = property(lambda self: self)

    def unary_unary(self, _method):
        return self

    def future(self, request, **_how):
        """One request after the other, as they go over one connection."""
        call = SimpleNamespace(add_done_callback=lambda done: setattr(call, "done", done))
        self.free_at = max(self.free_at, self.tab.now + self.rng.uniform(*self.way))
        self.at(self.free_at - self.tab.now, self.arrives, Message(request).str_at(1), call)
        return call

    def arrives(self, name, call) -> None:
        status = self.answers.pop(0) if self.answers else 3 if self.rng.random() < 0.1 else 1
        if status != 1:
            self.excused = True                             # not ready for it
        elif self.tab.now - self.done.get(name, 0.0) < 0.2:
            status, self.excused = 4, True                  # the same one again
        else:
            self.done[name] = self.tab.now
            self.change(name)
        self.at(self.rng.uniform(*self.way), lambda: call.done(FakeCall(status)))

    def change(self, name) -> None:
        self.game.do(name)
        ship = self.ship()
        self.at(self.lag, self.frame, ship)
        for system, on in ship.power:
            was, turn = self.power_next[system]
            if on != was:
                self.power_next[system] = on, turn + 1
                self.at(self.lag + self.rng.choice(self.steps), self.step, system, on, turn + 1)

    def step(self, system, on, turn) -> None:
        if self.power_next[system] == (on, turn):           # not switched back meanwhile
            self.power[system] = on
            self.frame(self.seen)

    def ship(self):
        return sc_telemetry.decode_frame(self.game.frame()).ship

    def frame(self, ship) -> None:
        self.seen = replace(ship, power=tuple(self.power.items()))
        self.worker._see(self.seen, PLAYER)
        self.tab.show_ship(self.seen)

    # -- the player

    def press(self, wait, control, choice="") -> None:
        """*choice* on *control*, or for none the other one, *wait* seconds after the last
        press. An action of the game's in its place is a key of the player's own."""
        self.run(wait)
        self.tab._settle()
        choice = choice or ("off" if self.tab.showing(control) == "on" else "on")
        self.presses.append((round(self.tab.now, 2), control, choice))
        if choice.startswith("v_"):
            self.meant.do(choice)
            self.change(choice)
            return
        before = len(self.tab.sent)
        self.tab.press(control, choice)
        if len(self.tab.sent) == before:
            return                      # one too soon after another is none, or Shields On in NAV
        if control in self.flips:
            self.meant.switches[control] = choice == "on"
            return
        for each in filter(None, ((control, choice), AND_THEN.get((control, choice)))):
            self.meant.do(ACTIONS[each[0]][each[1]])
        self.guns = {"weapons": choice, "power": "on" if choice == "on" else ""}.get(
            control, self.guns)

    def play(self) -> "Played":
        draw = self.rng.choice
        self.way = draw((self.way, self.way, (0.3, 0.6)))
        for _ in range(self.rng.randint(2, 6)):
            wait, control = draw(self.gaps), draw((
                "power", "power", "weapons", "engines", "shields", "mode", *self.flips))
            self.press(wait, control, "" if control in self.flips else draw(list(ACTIONS[control])))
        if self.rng.random() < 0.4:                         # and a key of the game's
            self.run(self.rng.uniform(1.0, 3.5))
            self.tab._settle()
            if (not self.tab._waiting and not self.worker._due      # the ship has followed
                    and self.free_at <= self.tab.now and self.tab.showing("engines") == "on"):
                self.press(0, "engines", "v_power_set_thrusters_off")
        return self.wait_for_it()

    def wait_for_it(self) -> "Played":
        for _ in range(30):
            self.run(0.5)
            self.tab._settle()
        return self

    def stands(self, game) -> dict:
        ship = sc_telemetry.decode_frame(game.frame()).ship
        return {control: control_state(control, ship, None).choice
                for control in ("mode", "weapons", "engines", "shields", *self.flips)}

    def lost(self) -> dict:
        """What the ship does not have as the player wants it. Of the weapons nobody can tell
        after All Off, nor in a ship that is off: the game says that they are on
        (cig-oss/starcitizen-sdk#16)."""
        has, wants = self.stands(self.game), self.stands(self.meant)
        is_on = any(on for system, on in self.game.power.items() if system != "weapons")
        wants["weapons"] = self.guns if is_on else ""
        return {control: stands for control, stands in has.items()
                if wants[control] not in ("", stands)}


@pytest.mark.parametrize("presses, answers, says_no", [
    # On so soon after Off that the feed has the engines on yet, and the game not ready for
    # them: nobody asked again.
    (((1, "power", "off"), (0.03, "power", "on")), (1, 1, 3), False),
    # Off, On and Off: the last one is the same action again within 200 ms.
    (((1, "power", "off"), (0.03, "power", "on"), (0.06, "power", "off")), (), False),
    # That one overtaken by Engines On, and the answer to the first Off comes after it.
    (((1, "power", "off"), (0.03, "power", "on"), (0.15, "power", "off"),
      (0.45, "engines", "on")), (), True),
    # The engines run, the game is not ready to hear it, and the player puts them off.
    (((1, "power", "on"), (1.2, "engines", "v_power_set_thrusters_off")), (1, 3, 3), False),
    # All Off and Engines On: the ship is never off in between, but all of the rest is.
    (((1, "power", "off"), (0.3, "engines", "on")), (), False),
    (((1, "power", "off"), (0.3, "engines", "on"), (0.3, "weapons", "on"),
      (0.3, "shields", "on")), (), False),
    # The same before the game had taken All Off: nobody asks for it any more.
    (((1, "power", "off"), (0.2, "engines", "on"), (0.2, "shields", "on")), (3,), True),
])
def test_orders_that_went_wrong_once(qapp, english_ui, presses, answers, says_no):
    """Found by thousands of the next test's, which has them only now and then."""
    tab = Tab()
    played = Played(tab, Steady())
    assert dict(played.ship().power)["engines"] and not played.game.starting
    played.lag, played.answers, played.steps = 0.4, list(answers), (0,)
    for press in presses:
        played.press(*press)
    played.wait_for_it()
    assert bool(played.refused) is says_no
    assert says_no or not played.lost()
    tab.deleteLater()


@pytest.mark.parametrize("off, then, answers, starting, lines", [
    ("power", (0.25, "engines", "on"), (), 99, [("engines", "on", False)]),
    ("power", (1.0, "power", "on"), (), 99, [("power", "on", False)]),
    ("power", (1.0, "power", "on"), (), 1, []),
    ("engines", (1.0, "power", "on"), (), 1, []),
    ("engines", (1.0, "power", "on"), (), 99, [("power", "on", False)]),
    # The game took All Off only when asked again, so the ship went off later yet.
    ("power", (1.0, "power", "on"), (3,), 99, [("power", "on", False)]),
    ("power", (1.0, "power", "on"), (3,), 1, []),
])
def test_the_ship_from_before_is_no_proof(qapp, english_ui, off, then, answers, starting, lines):
    """A ship's systems go off one after the other, so the feed has the engines on for a while
    after All Off. They stayed off in a ship that was only starting: the reader did not ask for
    them again, and the tab said nothing."""
    tab = Tab()
    played = Played(tab, Steady())
    played.lag, played.steps, played.answers = 0.4, (0.8,), list(answers)
    played.game.starting = starting
    played.press(1, off, "off")
    played.press(*then)
    played.wait_for_it()
    assert played.refused == lines and bool(played.lost()) is bool(lines)
    tab.deleteLater()


@pytest.mark.parametrize("gap", [0.25, 0.4, 0.6, 0.9])
def test_nor_with_a_game_that_is_slow_to_answer(qapp, english_ui, gap):
    """Counted from when All Off was asked for and not from when the game took it, a frame from
    before that ended what All On asks for as well. The engines stayed off, with no line or one
    that All On was refused."""
    tab = Tab()
    played = Played(tab, Steady())
    played.lag, played.steps, played.way = 0.05, (1.2,), (0.3, 0.3)
    played.game.starting = 1                    # and says OK to its engines once for nothing
    played.press(1, "power", "off")
    played.press(gap, "power", "on")
    played.wait_for_it()
    assert not played.refused and not played.lost()
    tab.deleteLater()


@pytest.mark.parametrize("seed", range(4))
def test_whatever_is_pressed_the_ship_ends_on_it_or_a_line_says_no(qapp, english_ui, seed):
    """Two reviews found one order after the other where a press was lost or undone."""
    rng, said_no = random.Random(seed), 0
    for _ in range(50):
        tab = Tab()
        played = Played(tab, rng).play()
        has = played.stands(played.game)
        assert played.refused or not played.lost(), played.presses
        assert played.excused or not played.refused, (played.refused, played.presses)
        assert {control: tab.showing(control) for control in has} == has, played.presses
        assert not tab._waiting and not played.todo, played.presses
        said_no += bool(played.refused)
        tab.deleteLater()
    assert said_no < 25


class TestTheReader:
    def test_a_press_reaches_the_game_once(self, reading, game, caplog):
        caplog.set_level(logging.INFO)
        game.gear_s = 60.0                                  # the test says when it is down
        reading.live()
        assert reading.press("gear", "down") == ("gear", "down", True, False)
        assert game.pressed == ["v_deploy_landing_system"]
        assert game.requests == [[1]]                       # the name, and no key held
        # The feed shows it on its way and then done.
        assert pump_until(lambda: reading.snapshot.ship.gear == "deploying")
        game.gear_at = 0.0
        assert pump_until(lambda: reading.snapshot.ship.gear == "deployed")
        assert not pump_until(lambda: game.pressed[1:], 0.4)
        said = [r.getMessage() for r in caplog.records if "Game controls" in r.getMessage()]
        assert said == ["Game controls: gear down: OK"]
        assert game.passphrase not in caplog.text

    def test_reading_alone_never_asks_for_anything(self, reading, game):
        reading.live()
        seen = []
        reading.worker.state_changed.connect(seen.append)
        game.do("v_master_mode_set_nav")                    # the player's own keys
        assert pump_until(lambda: len(seen) >= 5)
        assert game.pressed == [] and reading.answers == [] and reading.asked == []

    @pytest.mark.parametrize("status, off, asked", [
        (1, True, True),        # it says OK: the option decides if nothing comes of it
        (5, True, True), (5, False, True),
    ])
    def test_a_refusal(self, qapp, game, status, off, asked):
        game.status = status
        reading = Reading(game, off=lambda source: off).live()
        try:
            answer = reading.press("lights", "on")
            assert answer == ("lights", "on", status == 1, off and asked)
            assert reading.asked == ["PTU"]                             # whose passphrase it took
            assert game.pressed == ["v_lights_on"]
        finally:
            reading.stop()

    @pytest.mark.parametrize("not_yet", [[3], [3, 7]])
    def test_a_press_the_game_is_not_ready_for_is_asked_again(
            self, reading, game, caplog, not_yet):
        """It comes just as the game gets its focus back from the drawer."""
        caplog.set_level(logging.INFO)
        game.first = list(not_yet)
        assert reading.live().press("gear", "down") == ("gear", "down", True, False)
        assert game.pressed == ["v_deploy_landing_system"] * (len(not_yet) + 1)
        said = [r.getMessage() for r in caplog.records if "Game controls" in r.getMessage()]
        assert said == [
            *(f"Game controls: gear down: {game_controls.STATUSES[status]} (said the game), "
              "asking again" for status in not_yet), "Game controls: gear down: OK"]

    @pytest.mark.parametrize("status", [3, 7])
    def test_and_not_for_ever(self, reading, game, status):
        """In a menu or a cutscene it is not ready later either. It does take
        controls, so its option is not the reason."""
        game.status = status
        assert reading.live().press("gear", "down") == ("gear", "down", False, False)
        assert len(game.pressed) == 3 and reading.asked == []
        assert sum(reading.worker.ASK_AGAIN_S) < 1.0
        assert not pump_until(lambda: len(game.pressed) > 3, 0.6)

    def test_never_as_soon_as_the_game_takes_for_the_same_press_twice(self):
        """It refuses the same action again within 200 ms, and that would read
        as taken."""
        assert min(GameTelemetryWorker.ASK_AGAIN_S) > 0.2 and REPEAT_S >= 0.2

    def test_a_newer_press_goes_before_an_older_ones_second_try(self, reading, game, put_off):
        """On, which the game is not ready for, and Off right after it: On
        asked for again would leave the headlights on."""
        game.first = [3]
        reading.worker.press_control("lights", "on")
        assert pump_until(lambda: put_off)
        reading.worker.press_control("lights", "off")
        assert pump_until(lambda: len(game.pressed) == 2)
        put_off.pop()()
        assert not pump_until(lambda: len(game.pressed) > 2, 0.4)
        assert game.pressed == ["v_lights_on", "v_lights_off"]
        # Two mining modules are two presses, whichever comes first.
        game.first = [3]
        reading.worker.press_control("mining_module", "1")
        assert pump_until(lambda: put_off)
        reading.worker.press_control("mining_module", "2")
        assert pump_until(lambda: len(game.pressed) == 4)
        put_off.pop()()
        assert pump_until(lambda: len(game.pressed) == 5)
        assert game.pressed[2:] == [f"v_mining_use_consumable{n}" for n in (1, 2, 1)]

    @pytest.mark.parametrize("first, then", [
        (("power", "on"), ("weapons", "off")), (("power", "off"), ("shields", "on")),
        (("engines", "off"), ("power", "on"))])
    def test_a_late_all_power_undoes_no_newer_press_on_a_part_of_it(
            self, reading, game, put_off, first, then):
        """All On, which the game is not ready for, and Weapons Off right after it: All
        asked for again had the weapons on again. Nor the other way round."""
        game.first = [3]
        reading.worker.press_control(*first)
        assert pump_until(lambda: put_off)
        reading.worker.press_control(*then)
        sent = [THE_LIST[first], THE_LIST[then],
                *([THE_LIST["engines", "on"]] if then == ("power", "on") else [])]
        assert pump_until(lambda: game.pressed == sent)
        put_off.pop(0)()                                    # the first press's second try
        assert not pump_until(lambda: game.pressed != sent, 0.4)

    @pytest.fixture
    def put_off(self, reading, game):
        """What the reader is to do later, for a test to do now. The ship is switched off, and
        the player has pressed Weapons before, which counts for All power and not for the
        engines."""
        reading.live()
        reading.press("weapons", "on")
        game.do("v_power_set_off")
        game.pressed.clear()
        assert pump_until(lambda: control_state(
            "power", reading.snapshot.ship, None) == ControlState("off"))
        tasks = []
        reading.worker._later = lambda _s, what, *args: tasks.append(lambda: what(*args))
        return tasks

    def test_all_power_on_starts_the_engines_as_well(self, reading, game, put_off):
        """The game's own leaves them off: "All power which doesn't actually turn on
        everything". And that is once: when the player puts them off with a key of the
        game's, nobody switches them on again."""
        both = [THE_LIST["power", "on"], THE_LIST["engines", "on"]]
        reading.worker.press_control("power", "on")
        assert pump_until(lambda: put_off and not reading.worker._due)
        assert pump_until(lambda: all(on for _name, on in reading.snapshot.ship.power))
        game.do("v_power_set_thrusters_off")
        assert pump_until(lambda: not dict(reading.snapshot.ship.power)["engines"])
        put_off.pop()()
        assert not pump_until(lambda: game.pressed != both, 0.4) and not put_off
        # In a ship that runs as well: the feed may be a moment behind.
        game.do("v_power_set_on")
        reading.worker.press_control("power", "on")
        assert pump_until(lambda: game.pressed == both * 2)
        # Not where the game took no power.
        game.status = 5
        reading.press("power", "on")
        assert not pump_until(lambda: game.pressed[5:], 0.4)

    @pytest.mark.parametrize("then, starts", [
        (("weapons", "off"), True), (("shields", "off"), True), (("engines", "off"), False),
        (("power", "off"), False)])
    def test_a_newer_press_on_them_alone_keeps_the_engines_off(
            self, reading, game, put_off, then, starts):
        """Weapons Off right after All On, before the game had answered, and nobody asked for
        the engines any more."""
        game.hold = hold = threading.Event()
        reading.worker.press_control("power", "on")
        assert pump_until(lambda: game.pressed)
        game.hold = None
        reading.press(*then)
        hold.set()
        sent = [THE_LIST["power", "on"], THE_LIST[then], *([THE_LIST["engines", "on"]] * starts)]
        assert pump_until(lambda: game.pressed == sent)
        assert not pump_until(lambda: game.pressed != sent, 0.4)
        assert game.power["engines"] is starts

    @pytest.mark.parametrize("starting", [2, 99])
    def test_a_ship_that_is_only_starting_is_asked_for_its_engines_again(
            self, reading, game, put_off, starting):
        """It may say OK to them and stay as it is, but not again and again."""
        game.starting = starting
        reading.worker.press_control("power", "on")
        for times in (1, 2, 3):
            assert pump_until(lambda: len(game.pressed) == 1 + times)
            assert pump_until(lambda: put_off) is True if times < 3 else not put_off
            put_off.pop()() if put_off else None
        assert not pump_until(lambda: put_off or len(game.pressed) > 4, 0.4)
        assert game.pressed == [THE_LIST["power", "on"], *[THE_LIST["engines", "on"]] * 3]
        assert game.power["engines"] is (starting == 2)

    @pytest.mark.parametrize("how", ["got out", "switched off"])
    def test_nor_once_there_is_nothing_to_ask_for(self, reading, game, put_off, how):
        """The player got out of the ship, or took the tick off Enable game controls."""
        game.starting = 99
        reading.worker.press_control("power", "on")
        assert pump_until(lambda: put_off and len(game.pressed) == 2)
        if how == "got out":
            game.in_ship = False
            assert pump_until(lambda: not reading.worker._due)
        else:
            reading.worker._allowed = lambda: False
        put_off.pop()()
        assert not pump_until(lambda: game.pressed[2:], 0.4) and not put_off

    def test_a_press_the_game_was_not_ready_for_ends_with_the_switch(self, reading, game, put_off):
        game.first = [3]
        reading.worker.press_control("gear", "down")
        assert pump_until(lambda: put_off)
        reading.worker._allowed = lambda: False
        put_off.pop()()
        assert not pump_until(lambda: game.pressed[1:], 0.4)

    def test_nor_once_the_player_wants_them_off(self, reading, game, put_off):
        game.starting = 99
        reading.worker.press_control("power", "on")
        assert pump_until(lambda: put_off and len(game.pressed) == 2)
        reading.press("engines", "off")
        put_off.pop()()
        assert not pump_until(lambda: game.pressed[3:], 0.4) and not put_off

    def test_two_parts_of_the_power_are_two_things(self, reading, game, put_off):
        game.first = [3]
        reading.worker.press_control("weapons", "off")
        assert pump_until(lambda: put_off)
        reading.worker.press_control("shields", "off")
        assert pump_until(lambda: len(game.pressed) == 2)
        put_off.pop()()
        assert pump_until(lambda: game.pressed[2:] == ["v_power_set_weapons_off"])

    @pytest.mark.parametrize("control, choice", [("ship", "dock"), ("foot", "mobiglas")])
    def test_a_toggle_is_not_undone_by_an_older_press_of_it(
            self, reading, game, put_off, control, choice):
        """The game says nothing back about those. Each time it takes one it
        switches over, so the last try of the first press would undo the second."""
        game.first = [3, 3]
        reading.worker.press_control(control, choice)
        assert pump_until(lambda: put_off)
        put_off.pop()()                                         # and asked for once more
        assert pump_until(lambda: put_off)
        reading.worker.press_control(control, choice)
        assert pump_until(lambda: len(game.pressed) == 3)
        put_off.pop()()
        assert not pump_until(lambda: len(game.pressed) > 3, 0.4)

    def test_what_the_tab_shows_comes_with_its_frame(self, reading, game):
        """Not with the next of the few snapshots a second."""
        reading.worker.EMIT_INTERVAL_S = 3600.0
        game.gear_s = 60.0                                  # on its way for as long as it takes
        reading.live()
        for change, seen in (
                ("v_lights_on", lambda ship, player: ship.lights_on),
                ("v_deploy_landing_system", lambda ship, player: ship.gear == "deploying"),
                ("v_set_mining_mode", lambda ship, player: player.operator_mode == "mining"),
                ("v_power_set_weapons_off", lambda ship, player: not dict(ship.power)["weapons"])):
            game.do(change)                                 # the player's own key
            assert pump_until(
                lambda: seen(reading.snapshot.ship, reading.snapshot.player), 2.0), change

    def test_a_call_the_game_does_not_take(self, reading, game, caplog):
        caplog.set_level(logging.INFO)
        game.error = grpc.StatusCode.PERMISSION_DENIED
        assert reading.live().press("lights", "on") == ("lights", "on", False, True)
        assert "PERMISSION_DENIED (the game has Game Telemetry Actions off)" in caplog.text
        assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
        # The feed goes on.
        game.error = None
        assert reading.press("lights", "on") == ("lights", "on", True, False)

    def test_an_option_that_cannot_be_read_is_not_said_to_be_off(self, qapp, game):
        def broken(source):
            raise OSError("the profile is held")

        game.status = 5
        reading = Reading(game, off=broken).live()
        try:
            assert reading.press("lights", "on") == ("lights", "on", False, False)
        finally:
            reading.stop()

    def test_with_no_feed_it_says_no_at_once(self, qapp):
        worker = GameTelemetryWorker(address="127.0.0.1:1", actions_off=lambda source: True)
        answers = []
        worker.control_answered.connect(lambda *answer: answers.append(answer))
        worker.press_control("gear", "down")
        assert answers == [("gear", "down", False, False)]

    def test_a_press_never_waits_for_the_game(self, reading, game):
        """Nor does closing with one on its way."""
        reading.live()
        game.answer_s = 60.0
        reading.worker.press_control("gear", "down")
        assert pump_until(lambda: game.pressed) and reading.answers == []
        reading.stop()                                      # which waits 5 s at the most

    def test_an_answer_that_comes_after_the_end_is_dropped(self, reading, game, caplog):
        """Queued then, it would call a slot of a reader that was let go."""
        caplog.set_level(logging.INFO)
        reading.live()
        game.answer_s = 60.0
        reading.worker.press_control("gear", "down")
        assert pump_until(lambda: game.pressed)
        reading.stop()                                      # cancels the call: that is its answer
        assert pump_until(lambda: "Game controls: gear down: " in caplog.text)
        assert not pump_until(lambda: reading.answers, 0.2)


class Line:
    """The way to the game: what it was asked for, in order. The test answers."""

    metadata, channel = (), property(lambda self: self)

    def __init__(self):
        self.sent, self.calls = [], []

    def unary_unary(self, _method):
        return self

    def future(self, request, **_how):
        call = SimpleNamespace(add_done_callback=lambda done: setattr(call, "done", done))
        self.sent.append(Message(request).str_at(1))
        self.calls.append(call)
        return call

    def answer(self, status=1) -> None:
        self.calls[-1].done(FakeCall(status))


class TestTheReadersThreads:
    """The player presses in the window's. What is asked for later, the answers and the frames
    each come in another, so one could get between a look and what was done about it."""

    @pytest.fixture
    def worker(self, qapp):
        worker = GameTelemetryWorker(clock=lambda: worker.now)
        worker._stream, worker.later, worker.now = Line(), [], 100.0
        worker._later = lambda _s, what, *args: worker.later.append(lambda: what(*args))
        return worker

    @staticmethod
    def meanwhile(what, *args):
        """*what* in a thread of its own, started once: it gets a moment, or waits its turn."""
        thread = threading.Thread(target=what, args=args)

        def start() -> bool:
            if thread.ident is None:
                thread.start()
                thread.join(0.2)
            return True

        return thread, start

    @pytest.mark.parametrize("first, status", [(("engines", "on"), 3), (("power", "on"), 1)])
    def test_the_players_press_has_the_last_word(self, worker, first, status):
        """Engines On for the second time, or the rest of All On, as they press Engines Off."""
        worker.press_control(*first)
        worker._stream.answer(status)
        off, worker._allowed = self.meanwhile(worker.press_control, "engines", "off")
        worker.later.pop()()
        off.join()
        assert worker._stream.sent[-2:] == [THE_LIST["engines", "on"], THE_LIST["engines", "off"]]

    def test_a_frame_ends_only_what_it_was_looked_at_for(self, worker, monkeypatch):
        """All On is taken once more as a frame has the engines on from the time before."""
        def press() -> None:
            worker.press_control("power", "on")
            worker._stream.answer()

        press()
        due, look = worker._due, game_controls.control_state
        again, start = self.meanwhile(press)
        monkeypatch.setattr(game_controls, "control_state", lambda *how: start() and look(*how))
        worker._see(SHIP, PLAYER)
        again.join()
        assert due and worker._due and worker._due != due

    def test_an_order_whose_answer_got_lost_counts_as_well(self, worker):
        """All Off, whose answer never came, and All On: with no word of the first, a frame from
        before it ended the engines' part, and they stayed off."""
        worker.press_control("power", "off")
        worker.now += 0.5
        worker.press_control("power", "on")
        worker._stream.answer()
        for wait, engines in ((0.1, True), (1.2, False)):
            worker.now += wait
            worker._see(replace(SHIP, power=powered(engines=engines)), PLAYER)
        worker.later.pop()()
        assert worker._stream.sent[2:] == [THE_LIST["engines", "on"]] * 2

    def test_a_ship_the_player_has_switched_off_stays_off(self, worker):
        """By a key of the game's, after All On and before its engines ran: they were asked for
        once more, and came on by themselves."""
        worker.press_control("power", "on")
        worker._stream.answer()
        for power in (ALL_OFF, powered(engines=False), ALL_OFF):
            assert worker._due
            worker._see(replace(SHIP, power=power), PLAYER)
        worker.later.pop()()
        assert worker._stream.sent[1:] == [THE_LIST["engines", "on"]] and not worker.later

    @pytest.mark.parametrize("by_key", [True, False])
    def test_a_toggle_the_player_used_meanwhile_is_not_asked_for_again(self, worker, by_key):
        """Decoupled, which the game was not ready for, and then their own key for it: the second
        try had the ship coupled again."""
        worker.press_control("decoupled", "on")
        worker._stream.answer(3)
        worker._see(replace(SHIP, switches=(("decoupled", by_key),)), PLAYER)
        worker.later.pop()()
        assert len(worker._stream.sent) == (1 if by_key else 2)

    def test_nor_does_one_fail_without_a_ship(self, worker):
        """Decoupled as they got up: the game was not ready for it, and the next frame had no
        ship to look at. The second try raised on its timer's thread, and the tab never heard."""
        told = []
        worker.control_answered.connect(lambda *answer: told.append(answer))
        worker.press_control("decoupled", "on")
        worker._stream.answer(3)
        worker._see(None, WALKING)
        worker.later.pop()()
        worker._stream.answer()
        assert told == [("decoupled", "on", True, False)]


# -- the Controls tab -------------------------------------------------------------------

class Tab(ControlsSection):
    """The tab with a clock of the test's own, and what it asked the game for."""

    def __init__(self):
        super().__init__()
        self.sent, self.now, self.changes = [], 100.0, 0
        self._clock = lambda: self.now
        self.control_pressed.connect(lambda *press: self.sent.append(press))
        self.changed.connect(lambda: setattr(self, "changes", self.changes + 1))

    def show_ship(self, ship=SHIP, player=PLAYER, **changes):
        self.status = STATUS_LIVE
        self.set_state(TelemetrySnapshot(replace(ship, **changes) if ship else None, player))
        return self

    def walk(self):
        return self.show_ship(ship=None, player=WALKING)

    def button(self, control, choice) -> QPushButton:
        return self._buttons[control][choice]

    def click(self, control, choice):
        """A press, a little after the one before it."""
        self.now += REPEAT_S
        self.button(control, choice).click()

    def look(self, control) -> str:
        """The control's buttons: * lit, - greyed."""
        return " ".join(choice + "*" * button.isChecked() + "-" * (not button.isEnabled())
                        for choice, button in self._buttons[control].items())

    def shows(self) -> set:
        """The controls on the page now."""
        return {control for control, buttons in self._buttons.items()
                if next(iter(buttons.values())).isVisibleTo(self)}


@pytest.fixture
def tab(qapp, english_ui):
    tab = Tab()
    yield tab.show_ship()
    tab.deleteLater()


def _tiles(section, control) -> TileLayout:
    """The layout a block of buttons is in."""
    button = next(iter(section._buttons[control].values()))
    return next(tiles for tiles in section.findChildren(TileLayout) if tiles.indexOf(button) >= 0)


def _fit_the_drawer(folder: str) -> None:
    """The drawer as wide as it opens, with the letters a player sees, in each
    of the tab's states: which names are cut, lit or not. A process of its own
    does this, since Windows' fonts are not the ones the other tests draw with."""
    app = QApplication([])
    AppSettings._backend = JsonSettings(Path(folder) / "config.json")
    drawer = BlueprintDrawer()
    drawer.setFont(QFont("Segoe UI", 9))
    drawer.show()
    drawer.open_section(CONTROLS_TAB)
    section = drawer.controls
    cut, columns = [], {}
    for language in LANGUAGES:
        i18n.set_language(language)
        drawer.retranslate_ui()
        for ship, player in ((SHIP, PLAYER), (SHIP, doing("mining")), (SHIP, doing("salvage")),
                             (None, WALKING)):
            drawer.set_telemetry(STATUS_LIVE, TelemetrySnapshot(ship, player))
            app.processEvents()
            if section._scroll.horizontalScrollBar().maximum():
                cut.append((language, player.operator_mode, "wider than the drawer"))
            for button in section.findChildren(QPushButton):
                if button.isVisible() and button.text():
                    font = QFont(button.font())
                    font.setBold(button.isCheckable())
                    if QFontMetrics(font).horizontalAdvance(button.text()) > button.width() - 2:
                        cut.append((language, button.text(), button.width()))
        columns[language] = _tiles(section, "operator").columns(section._scroll.viewport().width())
    print(json.dumps({"cut": cut, "columns": columns}))


SHIP_CONTROLS = {"mode", "gear", "lights", "operator", "power", "weapons", "engines", "shields"}
MINING = {control for control in ACTIONS if control.startswith("mining")}
SALVAGE = {control for control in ACTIONS if control.startswith("salvage")}
# The tab's own. The others are on the cockpit's pages alone.
ON_THE_TAB = [press for press in THE_LIST
              if press[0] in SHIP_CONTROLS | MINING | SALVAGE | {"foot", "emote"}
              and press != ("operator", "flight")]          # which has no button


class TestWhatTheTabShows:
    def test_how_the_ship_stands(self, tab):
        assert {control: tab.look(control) for control in SHIP_CONTROLS} == {
            "mode": "scm* nav", "gear": "up* down", "lights": "off* on",
            "operator": "combat* scanning quantum mining salvage refuel",
            "power": "off on*", "weapons": "off on*", "engines": "off on*", "shields": "off on*"}
        tab.show_ship(gear="deployed", lights_on=True, master_mode="nav",
                      power=powered(weapons=False, shield_generators=False),
                      player=doing("quantum"))
        assert tab.look("gear") == "up down*" and tab.look("lights") == "off on*"
        assert tab.look("mode") == "scm nav*" and tab.look("weapons") == "off* on"
        assert tab.look("operator") == "combat scanning quantum* mining salvage refuel"
        assert tab.sent == []

    def test_all_power_stays_on_with_the_three_off(self, tab):
        """The user's own case: weapons, engines and shields off by
        themselves leave the rest of the ship running."""
        for control in ("weapons", "engines", "shields"):
            tab.click(control, "off")
        assert tab.look("power") == "off on*"
        tab.show_ship(power=powered(weapons=False, engines=False, shield_generators=False,
                                    shield_emitters=False))
        assert tab.look("power") == "off on*" and tab.look("weapons") == "off* on"
        tab.show_ship(power=ALL_OFF)
        assert tab.look("power") == "off* on"

    def test_mining_and_salvage_bring_their_own_controls(self, tab):
        assert tab.shows() == SHIP_CONTROLS and tab.face == "ship"
        tab.show_ship(player=doing("mining"))
        assert tab.shows() == SHIP_CONTROLS | MINING
        assert tab._mode_headings["mining"].text() == "Mining"
        tab.show_ship(player=doing("salvage"))
        assert tab.shows() == SHIP_CONTROLS | SALVAGE
        tab.show_ship(player=doing("scanning"))
        assert tab.shows() == SHIP_CONTROLS

    def test_on_foot_it_has_the_first_person_ones(self, tab):
        tab.walk()
        assert tab.shows() == {"foot", "emote"} and tab.face == "foot"
        # Out of the seat, before the ship's last frame is forgotten.
        tab.show_ship()
        assert tab.face == "ship"
        tab.show_ship(player=WALKING)
        assert tab.face == "foot"
        tab.show_ship(ship=None, player=PlayerState(locomotion="eva"))
        assert tab.face == "foot" and tab.message == ""

    def test_a_control_the_ship_lacks_is_greyed(self, tab):
        tab.show_ship(gear=None, master_spooled=None, master_mode=None)
        assert tab.look("gear") == "up- down-" and tab.look("mode") == "scm- nav-"
        assert tab.look("lights") == "off* on"
        tab.press("gear", "down")
        assert tab.sent == []

    def test_with_no_feed_it_says_what_the_ship_tab_says(self, tab):
        tab.click("gear", "down")
        tab.answered("gear", "down", False, False)
        assert tab.note
        tab.set_status(STATUS_OFF)
        assert tab.message == tr("sco.telemetry_off") and tab.note == "" and tab.face is None
        tab.set_status(STATUS_WAITING)
        assert tab.message == tr("sco.telemetry_waiting_game")
        tab.show_ship(ship=None, player=None)               # the main menu
        assert tab.message == tr("sco.telemetry_waiting_player")
        tab.sent.clear()
        tab.press("gear", "down")
        assert tab.sent == []
        tab.show_ship()                                     # back in, nothing left waiting
        assert tab.message == "" and tab.look("gear") == "up* down"

    def test_nothing_takes_the_keyboard(self, tab):
        buttons = tab.findChildren(QPushButton)
        assert len(buttons) >= len(ON_THE_TAB) == 78
        assert all(b.focusPolicy() == Qt.FocusPolicy.NoFocus for b in buttons)      # #523

    def test_a_language_switch_reads_as_a_start_does(self, tab):
        i18n.set_language("german")
        tab.retranslate_ui()
        fresh = Tab().show_ship()
        for control, buttons in tab._buttons.items():
            for choice, button in buttons.items():
                assert button.text() == fresh.button(control, choice).text()
                assert not button.text().startswith(("sco.", "controls_"))
        assert tab.button("gear", "down").text() == "Ausfahren"
        assert tab.button("mode", "nav").text() == "NAV"
        assert tab.button("mining_module", "2").text() == "Modul 2"
        assert tab.button("salvage_spacing", "less").text() == "−"
        fresh.deleteLater()

    @pytest.mark.parametrize("language", ["english", "german", "japanese"])
    def test_the_emotes_go_by_name(self, qapp, english_ui, language):
        """The player looks one up by its name, in the language it shows in."""
        i18n.set_language(language)
        tab = Tab().walk()
        tiles = _tiles(tab, "emote")
        shown = [tiles.itemAt(n).widget().text() for n in range(tiles.count())]
        assert shown == sorted(shown, key=str.casefold) and len(set(shown)) == len(EMOTES)
        tab.deleteLater()

    def test_every_language_fits_the_drawer(self, tmp_path):
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        if not (fonts / "segoeui.ttf").is_file():
            pytest.skip("no Segoe UI on this PC")
        run = subprocess.run(
            [sys.executable, "-c", "import sys; from tests.test_game_controls import "
             "_fit_the_drawer; _fit_the_drawer(*sys.argv[1:])", str(tmp_path)],
            cwd=REPO, env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QPA_FONTDIR=str(fonts),
                               PYTHONIOENCODING="utf-8"),
            capture_output=True, encoding="utf-8", errors="replace", timeout=120)
        assert run.returncode == 0, run.stderr
        found = json.loads(run.stdout.splitlines()[-1])
        assert found["cut"] == []
        # Laid out for real: French's Ravitaillement leaves room for fewer.
        assert found["columns"]["english"] > found["columns"]["french"]


class TestTheModesOfTheShip:
    @staticmethod
    def _shown(tab) -> list:
        return [mode for mode, button in tab._buttons["operator"].items()
                if button.isVisibleTo(tab)]

    def test_they_go_by_its_gear(self, tab):
        always = ["combat", "scanning", "quantum"]
        for class_name, gear in (("MISC_Prospector", ["mining"]), ("AEGS_Gladius", []),
                                 ("MISC_Starfarer", ["refuel"]), ("DRAK_Vulture", ["salvage"]),
                                 ("NEWM_Ship", ["mining", "salvage"])):
            tab.show_ship(class_name=class_name)
            assert self._shown(tab) == always + gear
        # A mode the ship is in, by its own keys, shows and can be left.
        tab.show_ship(class_name="AEGS_Gladius", player=doing("mining"))
        assert self._shown(tab) == always + ["mining"] and "mining*" in tab.look("operator")
        tab.show_ship(class_name="AEGS_Gladius")
        assert self._shown(tab) == always

    def test_the_ones_that_show_close_up(self, tab):
        """With no gap where the others were, and no row for them."""
        tiles = _tiles(tab, "operator")
        heights = {}
        for class_name in ("NEWM_Ship", "AEGS_Gladius"):
            tab.show_ship(class_name=class_name)
            wide = 3 * (tiles.minimumSize().width() + tiles.spacing())
            assert tiles.columns(wide) == 3
            heights[class_name] = tiles.heightForWidth(wide)
            tiles.setGeometry(QRect(0, 0, wide, heights[class_name]))
            places = [tab.button("operator", mode).geometry() for mode in self._shown(tab)]
            assert len({(at.x(), at.y()) for at in places}) == len(places)
            assert len({at.x() for at in places}) == 3
            assert max(at.bottom() for at in places) + 1 == heights[class_name]
        assert heights["NEWM_Ship"] == 2 * heights["AEGS_Gladius"] + tiles.spacing()


class TestTheLayout:
    def test_a_group_of_buttons_fills_its_width(self, tab):
        """As many side by side as the longest name leaves room for, each as
        wide as the next, the last one ending where the rows do."""
        tab.show_ship(player=doing("refuel"))           # so that there are all six
        tiles = _tiles(tab, "operator")
        tile, gap = tiles.minimumSize(), tiles.spacing()
        for columns, rows in ((1, 6), (2, 3), (3, 2), (4, 2)):
            width = columns * tile.width() + (columns - 1) * gap
            assert tiles.columns(width) == columns
            assert tiles.columns(width - 1) == max(1, columns - 1)
            assert tiles.heightForWidth(width + 3) == rows * tile.height() + (rows - 1) * gap
            tiles.setGeometry(QRect(10, 20, width + 3, tiles.heightForWidth(width + 3)))
            places = [tiles.itemAt(n).geometry() for n in range(tiles.count())]
            assert places[0].topLeft() == QPoint(10, 20)
            assert places[columns - 1].right() == 10 + width + 3 - 1
            assert {place.height() for place in places} == {tile.height()}
            assert max(p.width() for p in places) - min(p.width() for p in places) <= 1
            assert places[columns].top() == 20 + tile.height() + gap
        assert tiles.columns(10_000) == sco_controls.TILE_COLUMNS

    def test_a_lit_name_has_room(self, tab):
        """In bold, for the controls that get lit."""
        tiles = _tiles(tab, "operator")
        widest = max(tiles.itemAt(n).sizeHint().width() for n in range(tiles.count()))
        assert tiles.minimumSize().width() == widest + sco_controls.BOLD_ROOM
        tiles = _tiles(tab, "mining")
        assert tiles.minimumSize().width() == max(
            tiles.itemAt(n).sizeHint().width() for n in range(tiles.count()))

    @pytest.fixture
    def window(self, qapp, english_ui, tmp_profile):
        """The tab in a window of its own that scales it (#734)."""
        drawer = BlueprintDrawer()
        drawer.show_docked()
        drawer.set_detached_visible(True)
        drawer.set_scale_with_window(True)
        drawer.set_telemetry(STATUS_LIVE, TelemetrySnapshot(SHIP, doing("salvage")))
        drawer.detach_section(CONTROLS_TAB, QRect(0, 0, 340, 560))
        [_drawer, window] = drawer.windows()
        yield drawer, window
        window.hide()
        drawer.hide()

    def test_it_fills_a_window_of_its_own(self, qapp, window):
        drawer, window = window
        section = drawer.controls

        def fitted(width, height):
            window.resize(width, height)
            for _ in range(6):
                qapp.processEvents()
            assert section._scroll.verticalScrollBar().maximum() == 0
            return window.scale, section._body.columns

        small, _one = fitted(700, 700)
        large, columns = fitted(1800, 1000)
        assert large > small and large > 1.3 and columns > 1
        names = section._buttons["operator"]["quantum"], section._captions["salvage_axis"]
        assert all(w.font().pointSizeF() > QApplication.font().pointSizeF() for w in names)
        # Back in the drawer it is as it was.
        drawer.attach_section(CONTROLS_TAB)
        for _ in range(6):
            qapp.processEvents()
        assert section._body.columns == 1
        assert names[0].font().pointSizeF() == pytest.approx(QApplication.font().pointSizeF())

    def test_the_line_moves_nothing_in_a_window_either(self, qapp, window):
        """Not the scale and not a button: it has its room before it shows."""
        drawer, window = window
        section = drawer.controls
        window.resize(1800, 1000)
        for _ in range(6):
            qapp.processEvents()
        button = section._buttons["operator"]["quantum"]
        before = window.scale, button.mapTo(window, QPoint()), section._scroll.height()
        button.click()
        for _ in range(6):
            qapp.processEvents()
        assert section.note == "You need to be in NAV mode."
        assert (window.scale, button.mapTo(window, QPoint()), section._scroll.height()) == before
        section._note_timer.timeout.emit()
        for _ in range(6):
            qapp.processEvents()
        assert (window.scale, button.mapTo(window, QPoint()), section._scroll.height()) == before


class TestAPress:
    @pytest.mark.parametrize("control, choice", ON_THE_TAB)
    def test_each_button_asks_for_its_own(self, tab, control, choice):
        if control in STATED:
            other = next(c for c in ACTIONS[control] if c != choice)
            on = other == "on"
            in_nav = choice in ("quantum", "scm")
            tab.show_ship(
                master_mode="nav" if in_nav else "scm",
                gear="deployed" if other == "down" else "retracted", lights_on=on,
                power=ALL_ON if on else ALL_OFF,
                player=doing("scanning" if choice != "scanning" else "combat"))
        elif control in ("foot", "emote"):
            tab.walk()
        else:
            tab.show_ship(player=doing("mining" if control in MINING else "salvage"))
        tab.click(control, choice)
        assert tab.sent == [(control, choice)] and tab.note == ""
        if control in STATED:
            assert f"{choice}*" in tab.look(control) and tab.look(control).count("*") == 1

    def test_it_shows_as_the_button_goes_down(self, tab):
        """Not once it is let go, nor once the game has answered, and nothing
        moves or fades on the way."""
        button = tab.button("lights", "on")
        tab.now += 1
        QTest.mousePress(button, Qt.MouseButton.LeftButton)
        assert tab.sent == [("lights", "on")] and tab.look("lights") == "off on*"
        QTest.mouseRelease(button, Qt.MouseButton.LeftButton)
        assert tab.sent == [("lights", "on")] and tab.look("lights") == "off on*"
        for step in (lambda: tab.answered("lights", "on", True, False), tab.show_ship,
                     lambda: tab.show_ship(lights_on=True), lambda: tab.show_ship(lights_on=True)):
            step()
            assert tab.look("lights") == "off on*"
        # The player's own key, a while later.
        tab.show_ship(lights_on=False)
        assert tab.look("lights") == "off* on"

    def test_a_button_held_down_is_one_press(self, tab):
        """However often the pointer slides off it and back on."""
        tab.walk()
        button = tab.button("foot", "flashlight")
        inside, outside = QPointF(button.rect().center()), QPointF(-60, -60)

        def mouse(kind, at, button_now, held):
            QApplication.sendEvent(button, QMouseEvent(
                kind, at, button.mapToGlobal(at), button_now, held,
                Qt.KeyboardModifier.NoModifier))

        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        tab.now += 1
        mouse(QEvent.Type.MouseButtonPress, inside, left, left)
        for _ in range(3):
            tab.now += 1
            mouse(QEvent.Type.MouseMove, outside, none, left)
            mouse(QEvent.Type.MouseMove, inside, none, left)
        mouse(QEvent.Type.MouseButtonRelease, inside, left, none)
        assert tab.sent == [("foot", "flashlight")]
        tab.now += 1
        mouse(QEvent.Type.MouseButtonPress, inside, left, left)
        assert tab.sent == [("foot", "flashlight")] * 2

    def test_a_refused_all_power_on_says_so(self, tab):
        """All reads On already, with one system off: the answer still counts."""
        tab.show_ship(power=powered(weapons=False))
        tab.click("power", "on")
        for _ in range(3):
            tab.show_ship(power=powered(weapons=False))         # frames come before the answer
        tab.answered("power", "on", False, True)
        assert tab.note == tr("sco.controls_actions_off") and tab.look("power") == "off on*"
        # Taken, there is nothing to say.
        tab.click("power", "on")
        tab.answered("power", "on", True, False)
        tab.now += CHANGE_WAIT_S + 1
        tab.show_ship()
        assert tab.note == ""

    def test_the_ships_time_starts_when_the_press_goes_out(self, tab):
        """Not while the mouse button is still held, which holds it back."""
        tab.click("gear", "down")
        tab.hold_back("gear")
        tab.now += CHANGE_WAIT_S * 3
        tab.show_ship()
        assert tab.look("gear") == "up down*" and tab.note == ""
        tab.went_out("gear")
        tab.now += CHANGE_WAIT_S - 0.1
        tab.show_ship()
        assert tab.look("gear") == "up down*" and tab.note == ""
        tab.now += 0.2
        tab.show_ship()
        assert tab.look("gear") == "up* down" and tab.note == tr("sco.controls_refused")

    def test_and_starts_again_when_the_game_takes_it(self, tab):
        """One that is slow to answer has the ship follow that much later."""
        tab.click("gear", "down")
        tab.now += CHANGE_WAIT_S - 0.5
        tab.show_ship()
        tab._wait_timer.stop()
        tab.answered("gear", "down", True, False)
        assert tab._wait_timer.isActive()
        tab.now += CHANGE_WAIT_S - 0.1
        tab.show_ship()
        assert tab.look("gear") == "up down*" and tab.note == ""
        tab.now += 0.2
        tab.show_ship()
        assert tab.look("gear") == "up* down" and tab.note == tr("sco.controls_refused")

    def test_a_tablet_hears_when_the_modes_own_controls_come(self, tab):
        """The mode is lit since the press: only its controls are new."""
        tab.click("operator", "mining")
        tab.answered("operator", "mining", True, False)
        before = tab.changes
        tab.show_ship(player=doing("mining"))
        assert tab.shows() == SHIP_CONTROLS | MINING and tab.changes > before

    def test_the_last_of_several_quick_ones_counts(self, tab):
        """On, off and on again before the ship has followed any of them."""
        for choice in ("on", "off", "on"):
            tab.click("lights", choice)
            assert f"{choice}*" in tab.look("lights")
        assert tab.sent == [("lights", "on"), ("lights", "off"), ("lights", "on")]
        tab.answered("lights", "off", False, True)          # late, for the one in between
        assert tab.look("lights") == "off on*" and tab.note == ""

    def test_a_double_click_is_one_press(self, tab):
        """The game refuses the same action again within 200 ms."""
        tab.click("lights", "on")
        tab.now += REPEAT_S / 2
        tab.button("lights", "on").click()
        assert tab.sent == [("lights", "on")]
        tab.walk()
        tab.click("foot", "flashlight")
        tab.now += REPEAT_S / 2
        tab.button("foot", "flashlight").click()
        assert tab.sent[1:] == [("foot", "flashlight")]
        tab.click("foot", "flashlight")                     # off again, on purpose
        assert tab.sent[2:] == [("foot", "flashlight")]

    def test_what_is_lit_already_sends_nothing_but_for_all_power(self, tab):
        for control, choice in (("gear", "up"), ("mode", "scm"), ("operator", "combat")):
            tab.click(control, choice)
            assert tab.sent == [] and f"{choice}*" in tab.look(control)     # nor unlights it
        # On brings back what was switched off by itself.
        tab.show_ship(power=powered(weapons=False))
        tab.click("power", "on")
        assert tab.sent == [("power", "on")] and tab.look("power") == "off on*"

    def test_all_off_stays_lit_with_one_of_them_off_as_well(self, tab):
        """The ship goes off a system at a time, and is on until the last of them."""
        tab.show_ship(power=ALL_ON)
        for control in ("power", "shields"):
            tab.now += 1
            tab.press(control, "off")
            tab.answered(control, "off", True, False)
        for off in ("weapons", "engines"), ("weapons", "engines", "shield_generators"):
            tab.now += 0.8
            tab.show_ship(power=powered(**dict.fromkeys(off, False)))
            assert tab.showing("power") == "off"
        tab.show_ship(power=powered(**dict.fromkeys(POWER_SYSTEMS, False)))
        assert tab.showing("power") == "off" and not tab._waiting and tab.note == ""

    def test_the_power_is_asked_for_whatever_it_shows(self, tab):
        """Shields Off right after All On, in a ship that was off: they read off yet, nothing
        was sent, and they came on."""
        tab.show_ship(power=ALL_OFF)
        for press in (("power", "on"), ("shields", "off"), ("power", "off"), ("engines", "on")):
            tab.click(*press)
            assert tab.sent[-1] == press
        # A press on All of it takes the place of one on a part.
        assert set(tab._waiting) == {"power", "engines"}
        tab.click("power", "on")
        assert set(tab._waiting) == {"power"}

    @pytest.mark.parametrize("shields, mode, says", [
        (False, "scm", "The game refused that. Try again in a moment."), (True, "scm", ""),
        (False, "nav", "")])
    def test_a_press_that_a_newer_one_overtook_says_so(self, tab, shields, mode, says):
        """All On, which the game was not ready for, and Weapons Off right after it: it is not
        asked for again, and the shields stayed off without a word. Where they are on it had
        nothing to do, nor in NAV, which keeps them off."""
        ship = {"master_mode": mode, "power": powered(shield_generators=shields)}
        tab.show_ship(**ship)
        tab.click("power", "on")
        tab.click("weapons", "off")
        tab.answered("weapons", "off", True, False)
        tab.now += REST_WAIT_S
        tab.show_ship(**ship | {"power": powered(shield_generators=shields, weapons=False)})
        assert tab.note == says and not tab._waiting

    def test_a_toggle_is_asked_for_once_until_the_ship_has_followed(self, tab):
        """Two on their way leave it by the moment."""
        assert TOGGLED == ("esp", "proximity", "decoupled")
        tab.show_ship(switches=(("decoupled", True), ("gravity", True)))
        for choice in ("off", "on", "off"):
            tab.now += REPEAT_S + 0.1
            tab.press("decoupled", choice)
            tab.press("gravity", choice)                   # one with an action for each way
        assert tab.sent == [
            ("decoupled", "off"), ("gravity", "off"), ("gravity", "on"), ("gravity", "off")]
        assert tab.showing("decoupled") == "off"
        tab.answered("decoupled", "off", True, False)
        tab.show_ship(switches=(("decoupled", False),))
        tab.press("decoupled", "on")
        assert tab.sent[-1] == ("decoupled", "on")

    def test_two_quick_presses_on_a_toggle_are_one(self, tab):
        """A double click asked for the way back as well: the ship was as before again, or the
        tab said for nothing that the game refused."""
        tab.show_ship(switches=(("decoupled", False),))
        tab.now += 1
        tab.press("decoupled", "on")
        tab.answered("decoupled", "on", True, False)
        tab.show_ship(switches=(("decoupled", True),))
        for wait in (0.15, 0.1):
            tab.now += wait
            tab.press("decoupled", "off")
        assert tab.sent == [("decoupled", "on")] and tab.showing("decoupled") == "on"
        tab.now += TOGGLED_S
        tab.press("decoupled", "off")
        assert tab.sent[1:] == [("decoupled", "off")]

    @pytest.mark.parametrize("control", ["locks", "esp", "proximity"])
    def test_what_the_game_does_not_do_is_never_sent(self, tab, control):
        """It says OK to it and nothing comes of it. What it reads still counts."""
        assert control in CIG_BUGS
        tab.show_ship(switches=(("esp", True), ("proximity", True)), doors_locked=True)
        for choice in ("off", "on"):
            tab.press(control, choice)
        assert tab.sent == [] and tab.note == "" and tab.showing(control) == "on"

    def test_all_power_off_goes_at_once(self, tab):
        tab.click("power", "off")
        assert tab.sent == [("power", "off")] and tab.look("power") == "off* on"
        assert tab.button("power", "off").text() == "Off"

    @pytest.mark.parametrize("choice, master, says", [
        ("quantum", "scm", "You need to be in NAV mode."),
        ("combat", "nav", "You need to be in SCM mode."),
    ])
    def test_a_mode_of_the_other_master_mode_says_what_it_needs(self, tab, choice, master, says):
        tab.show_ship(master_mode=master, player=doing("scanning"))
        before = tab.look("operator")
        tab.click("operator", choice)
        assert tab.sent == [] and tab.note == says and tab.look("operator") == before
        # Switched over, it goes, before the ship has said so itself.
        tab.click("mode", "nav" if master == "scm" else "scm")
        assert tab.note == ""
        tab.click("operator", choice)
        assert tab.sent[1:] == [("operator", choice)] and tab.note == ""

    @pytest.mark.parametrize("choice", ["scanning", "mining", "salvage", "refuel"])
    def test_the_others_go_in_both(self, tab, choice):
        for master in ("scm", "nav"):
            tab.show_ship(master_mode=master, player=doing("flight"))
            tab.click("operator", choice)
            assert tab.sent.pop() == ("operator", choice) and tab.note == ""
            tab.show_ship(master_mode=master, player=doing(choice))
            tab.answered("operator", choice, True, False)

    def test_there_is_no_flight_button(self, tab):
        """It did nothing in SCM. A ship that says it is in Flight lights none."""
        names = {button.text() for button in tab._buttons["operator"].values()}
        assert names == {"Combat", "Scanning", "Quantum", "Mining", "Salvage", "Refuel"}
        tab.show_ship(master_mode="nav", player=doing("flight"))
        assert "*" not in tab.look("operator")
        tab.click("operator", "quantum")
        assert tab.sent == [("operator", "quantum")]

    @pytest.mark.parametrize("mode", ["scanning", "mining", "salvage", "refuel"])
    @pytest.mark.parametrize("master, before, back", [
        ("scm", ["combat"], "combat"), ("scm", ["flight"], "flight"),
        ("scm", [], "combat"),                          # in it since the app was started
        # NAV is left by way of Flight, and a ship with guns never stays in that.
        ("scm", ["quantum", "flight", "combat"], "combat"), ("scm", ["combat", "flight"], "combat"),
        ("nav", ["quantum"], "quantum"), ("nav", ["quantum", "flight"], "flight"),
        ("nav", [], "quantum"), (None, ["flight"], "flight")])
    def test_a_mode_goes_off_again_with_a_second_press(
            self, qapp, english_ui, mode, master, before, back):
        """The ship goes back to the mode it was in without one. The game's own keys
        do that, and are none of the actions it takes from another app."""
        tab, ship = Tab(), replace(SHIP, master_mode=master, master_spooled=master and True)
        for earlier in (*before, mode):
            tab.show_ship(ship, doing(earlier))
        assert f"{mode}*" in tab.look("operator") and tab.sent == []
        tab.click("operator", mode)
        assert tab.sent == [("operator", back)] and tab.note == ""
        # It shows at once: Flight has no button to light.
        lit = [choice for choice in tab._buttons["operator"]
               if f"{choice}*" in tab.look("operator").split()]
        assert lit == ([] if back == "flight" else [back])
        tab.answered("operator", back, True, False)
        tab.show_ship(ship, doing(back))
        tab.now += CHANGE_WAIT_S + 1
        tab.show_ship(ship, doing(back))
        assert tab.note == ""
        if master != "nav" or mode == "scanning":           # and on again
            tab.click("operator", mode)
            assert tab.sent[1:] == [("operator", mode)]
        tab.deleteLater()

    def test_one_left_on_a_tablet_that_the_ship_is_out_of_already(self, tab):
        """Its page is a moment behind the ship."""
        for master, mode in (("scm", "combat"), ("nav", "quantum"), ("scm", "missile"),
                             ("scm", "flight")):
            tab.show_ship(master_mode=master, player=doing(mode))
            before = tab.look("operator")
            tab.press("operator", OFF)
            assert tab.sent == [] and tab.look("operator") == before and tab.note == ""

    def test_each_master_mode_has_one_of_its_own_to_go_back_to(self, tab):
        for master, before, back in (("nav", "quantum", "quantum"), ("scm", "combat", "combat"),
                                     ("nav", "flight", "flight"), ("scm", "scanning", "combat")):
            tab.show_ship(master_mode=master, player=doing(before))
            tab.show_ship(master_mode=master, player=doing("scanning"))
            tab.sent.clear()
            tab.click("operator", "scanning")
            assert tab.sent == [("operator", back)]
            tab.answered("operator", back, True, False)
            tab.show_ship(master_mode=master, player=doing(back))

    def test_nav_does_not_go_back_to_combat(self, tab):
        """The ship can be in it yet for a frame as it changes over. After that, Scanning
        pressed again in NAV said that it needs SCM, for as long as the player sat there."""
        for mode in ("combat", "quantum", "scanning"):
            tab.show_ship(master_mode="nav", player=doing(mode))
        tab.click("operator", "scanning")
        assert tab.sent == [("operator", "quantum")] and tab.note == ""

    @pytest.mark.parametrize("took", [True, False])
    @pytest.mark.parametrize("master, first, other", [
        ("scm", "combat", "flight"), ("nav", "quantum", "flight")])
    def test_one_the_ship_does_not_have_is_asked_for_once(self, tab, master, first, other, took):
        """Sat down in a ship that is scanning, the app cannot know what else it was in: one
        without guns has no Combat."""
        def refused(choice, off=False):
            tab.click("operator", "scanning")
            assert tab.sent.pop() == ("operator", choice)
            tab.answered("operator", choice, took, off)
            tab.now += CHANGE_WAIT_S + 0.1
            tab.show_ship(master_mode=master, player=doing("scanning"))
            assert tab.note == tr("sco.controls_actions_off" if off else "sco.controls_refused")

        tab.walk()
        tab.show_ship(master_mode=master, player=doing("scanning"))
        refused(first, off=True)                # that says nothing about the ship
        for choice in (first, other, first):
            refused(choice)

    def test_the_modes_a_ship_is_in_without_another_stay_lit(self, tab):
        for master, mode in (("scm", "combat"), ("nav", "quantum")):
            tab.show_ship(master_mode=master, player=doing(mode))
            tab.click("operator", mode)
            assert tab.sent == [] and f"{mode}*" in tab.look("operator")

    def test_a_double_click_on_a_mode_is_one_press(self, tab):
        """It would be on and off again, or off and on."""
        def double_click():
            tab.click("operator", "mining")
            tab.now += REPEAT_S / 2
            tab.button("operator", "mining").click()

        double_click()
        assert tab.sent == [("operator", "mining")] and "mining*" in tab.look("operator")
        tab.show_ship(player=doing("mining"))
        double_click()
        assert tab.sent[1:] == [("operator", "combat")] and "combat*" in tab.look("operator")

    def test_a_mode_can_be_taken_back_before_the_ship_is_in_it(self, tab):
        tab.click("operator", "mining")
        tab.click("operator", "mining")
        assert tab.sent == [("operator", "mining"), ("operator", "combat")]
        assert "combat*" in tab.look("operator")

    def test_a_ship_that_stays_in_a_mode_says_so(self, tab):
        tab.show_ship(player=doing("mining"))
        tab.click("operator", "mining")
        tab.answered("operator", "combat", True, False)
        tab.now += CHANGE_WAIT_S + 0.1
        tab.show_ship(player=doing("mining"))
        assert "mining*" in tab.look("operator") and tab.note == tr("sco.controls_refused")

    def test_all_power_on_is_done_once_the_engines_run(self, tab, caplog):
        """The reader asks for them as well, and again. A ship that never starts them says so,
        like any press that nothing came of."""
        def press_on():
            tab.show_ship(power=ALL_OFF)
            tab.now += 1
            tab.press("power", "on")
            tab.answered("power", "on", True, False)

        most = powered(engines=False)
        press_on()
        tab.now += CHANGE_WAIT_S + 0.1                      # longer than any other press gets
        tab.show_ship(power=most)
        assert tab.showing("power") == "on" and tab.showing("engines") == "off"
        assert tab.note == ""
        tab.show_ship(power=ALL_ON)
        tab.now += REST_WAIT_S
        tab.show_ship(power=most)                           # by the player's own key, later
        assert tab.note == ""
        press_on()
        tab.show_ship(power=most)
        tab.now += REST_WAIT_S + 0.1
        with caplog.at_level(logging.INFO, "src.gui.sco_controls"):
            tab.show_ship(power=most)
        assert tab.note == "The game refused that. Try again in a moment."
        assert "power on: the ship did not follow, it reads on (" in caplog.text
        assert "engines off" in caplog.text
        # Not where the player wants them off. They are yet, but the reader has to hear of
        # it, or it would go on asking for them.
        press_on()
        tab.show_ship(power=most)
        assert tab.showing("engines") == "off"
        tab.press("engines", "off")
        assert tab.sent[-1] == ("engines", "off")
        tab.answered("engines", "off", True, False)
        tab.now += REST_WAIT_S + 0.1
        tab.show_ship(power=most)
        assert tab.note == "" and tab.showing("power") == "on"

    @staticmethod
    def took(tab, *presses):
        """Each 0.4 seconds after the one before it, and the game takes it at once."""
        for press in presses:
            tab.now += 0.4
            tab.press(*press)
            tab.answered(*press, True, False)

    @pytest.mark.parametrize("came_on", [True, False])
    def test_what_the_player_changed_since_is_no_refusal(self, tab, came_on):
        """All On, Shields On, and NAV, which takes the shields off again: the line said that the
        game had refused them. The same where NAV came before they were on."""
        tab.show_ship(power=ALL_OFF)
        self.took(tab, ("power", "on"), ("shields", "on"))
        tab.now += 0.2
        tab.show_ship(power=ALL_ON if came_on else powered(shield_generators=False))
        assert ("shields" in tab._waiting) is not came_on
        self.took(tab, ("mode", "nav"))
        for wait in (0.4, CHANGE_WAIT_S):
            tab.now += wait
            tab.show_ship(master_mode="nav", power=powered(shield_generators=False))
        assert tab.showing("shields") == "off" and tab.note == "" and not tab._waiting

    def test_a_ship_seen_off_and_on_again_has_followed(self, tab):
        """A frame proves nothing for a while after a press the other way, when the feed can have
        the ship from before both. But one that has it off does, and the player's own key after
        that made it a refusal."""
        off = powered(engines=False)
        tab.show_ship(power=ALL_ON)
        self.took(tab, ("engines", "off"), ("engines", "on"))
        for power, waits in ((ALL_ON, True), (off, True), (ALL_ON, False), (off, False)):
            tab.now += 0.3
            tab.show_ship(power=power)
            assert ("engines" in tab._waiting) is waits
        assert tab.showing("engines") == "off"
        tab.now += CHANGE_WAIT_S
        tab.show_ship(power=off)
        assert tab.note == ""
        # One that no frame shows off has too, a while after the game took the last press.
        self.took(tab, ("engines", "on"), ("engines", "off"))
        tab.now += 0.4
        tab.press("engines", "on")
        tab.show_ship(power=off)                # one before the answer says nothing either
        tab.answered("engines", "on", True, False)
        for wait, waits in ((FRAME_LATE_S - 0.1, True), (0.2, False)):
            tab.now += wait
            tab.show_ship(power=ALL_ON)
            assert ("engines" in tab._waiting) is waits
        # With one like it before the other way, the ship can be on by that, so by the time alone.
        tab.show_ship(power=off)
        self.took(tab, ("engines", "on"), ("engines", "off"), ("engines", "on"))
        for power in (off, ALL_ON, off):
            tab.now += 0.3
            tab.show_ship(power=power)
            assert "engines" in tab._waiting and tab.showing("engines") == "on"
        tab.now += CHANGE_WAIT_S
        tab.show_ship(power=off)
        assert tab.note == tr("sco.controls_refused")
        # All On goes by all of its parts before the answer, and by the engines after it: one of
        # the others off says nothing about them.
        tab.show_ship(power=ALL_ON)
        tab.now += CHANGE_WAIT_S
        self.took(tab, ("power", "off"))
        tab.now += 0.4
        tab.press("power", "on")
        tab.show_ship(power=powered(shield_generators=False))
        tab.answered("power", "on", True, False)
        tab.show_ship(power=powered(shield_generators=False))
        assert "power" in tab._waiting
        tab.now += CHANGE_WAIT_S * 2
        tab.show_ship(power=ALL_ON)
        # Seen on from before alone, and never again, that is one.
        tab.show_ship(power=ALL_ON)
        self.took(tab, ("engines", "off"), ("engines", "on"))
        for wait, power in ((0.3, ALL_ON), (0.3, off), (CHANGE_WAIT_S, off)):
            tab.now += wait
            tab.show_ship(power=power)
        assert tab.note == tr("sco.controls_refused")

    @pytest.mark.parametrize("held", [True, False])
    def test_a_press_that_comes_late_to_the_game_is_a_late_one(self, tab, held):
        """All Off with the mouse button held for three seconds, or one that the game took three
        seconds for, and All On soon after that."""
        tab.show_ship(power=ALL_ON)
        tab.now += 1
        tab.press("power", "off")
        if held:
            tab.hold_back("power")
        tab.now += CHANGE_WAIT_S - 0.8
        if held:
            tab.went_out("power")
        else:
            tab.answered("power", "off", True, False)
        tab.now += 0.5
        self.took(tab, ("power", "on"))
        tab.show_ship(power=ALL_ON)             # it has not heard of All Off yet
        assert "power" in tab._waiting

    def test_the_games_option_is_said_all_the_same(self, tab):
        """It says OK while that is off, and in a ship that is off, or in NAV, the line went."""
        tab.show_ship(power=ALL_OFF)
        tab.press("weapons", "on")
        tab.answered("weapons", "on", True, True)
        tab.now += CHANGE_WAIT_S + 0.1
        tab.show_ship(power=ALL_OFF)
        assert tab.note == tr("sco.controls_actions_off")

    @pytest.mark.parametrize("off", [False, True])
    def test_one_the_ship_did_was_not_refused(self, tab, off):
        """Its answer got lost, which reads as a no: "The game refused that", with the gear down.
        Not where the game takes no controls, which the player has to hear."""
        tab.click("gear", "down")
        tab.show_ship(gear="deployed")
        tab.answered("gear", "down", False, off)
        assert tab.look("gear") == "up down*" and not tab._waiting
        assert tab.note == (tr("sco.controls_actions_off") if off else "")
        # Nor on the power, which can read so before the press.
        tab.now += 1
        tab.press("power", "on")
        tab.answered("power", "on", False, False)
        assert tab.note == tr("sco.controls_refused")

    def test_weapons_on_in_a_ship_that_is_off_is_no_refusal(self, tab):
        """The game has them on there, and the app shows them off, so it never saw them follow."""
        tab.show_ship(power=ALL_OFF)
        self.took(tab, ("weapons", "on"))
        for wait, stands in ((CHANGE_WAIT_S - 0.1, "on"), (0.2, "off")):
            tab.now += wait
            tab.show_ship(power=ALL_OFF)
            assert tab.showing("weapons") == stands and tab.note == ""
        # It is one where the game says no, or nothing, and on what the ship does show, and in
        # one that is on.
        tab.press("weapons", "on")
        tab.answered("weapons", "on", False, False)
        assert tab.note == tr("sco.controls_refused")
        for control, takes, power in (("weapons", False, ALL_OFF), ("shields", True, ALL_OFF),
                                      ("weapons", True, powered(weapons=False))):
            tab.now += 1
            tab.press(control, "on")
            if takes:
                tab.answered(control, "on", True, False)
            assert tab.note == ""
            tab.now += CHANGE_WAIT_S + 0.1
            tab.show_ship(power=power)
            assert tab.note == tr("sco.controls_refused")

    def test_the_log_has_all_of_the_power(self, tab, caplog):
        tab.click("power", "off")
        tab.now += CHANGE_WAIT_S + 0.1
        with caplog.at_level(logging.INFO, "src.gui.sco_controls"):
            tab.show_ship(power=(("powerplants", True), ("engines", False), ("sensors", True)))
        assert [record.getMessage() for record in caplog.records] == [
            "Game controls: power off: the ship did not follow, it reads on"
            " (powerplants on, engines off, sensors on)"]

    def test_the_log_has_how_the_ship_stood(self, tab, caplog):
        """What a player who says that a control does nothing can send."""
        tab.click("gear", "down")
        tab.answered("gear", "down", True, False)
        tab.now += CHANGE_WAIT_S + 0.1
        with caplog.at_level(logging.INFO, "src.gui.sco_controls"):
            tab.show_ship()
        assert [record.getMessage() for record in caplog.records] == [
            "Game controls: gear down: the ship did not follow, it reads up"]

    def test_and_both_flags_of_a_flight_setting(self, tab, caplog):
        """Which of the two is the switch was found out in game."""
        gravity = {"switches": (("gravity", True),),
                   "flags": (("gsafe", True, True), ("gravity", True, False))}
        tab.show_ship(**gravity)
        tab.press("gravity", "off")
        tab.now += CHANGE_WAIT_S + 0.1
        with caplog.at_level(logging.INFO, "src.gui.sco_controls"):
            tab.show_ship(**gravity)
        assert [record.getMessage() for record in caplog.records] == [
            "Game controls: gravity off: the ship did not follow, it reads on"
            " (enabled True, active False)"]

    @pytest.mark.parametrize("landed, says", [
        (True, "That doesn't work while landed."), (False, None), (None, None)])
    def test_the_speed_limiter_on_the_ground(self, tab, landed, says):
        """The game blocks it there, for as long as the ship is landed."""
        refused = tr("sco.controls_refused")
        tab.show_ship(landed=landed, switches=(("limiter", True), ("gravity", True)))
        for control, choice in (("limiter", "off"), ("limit", "less"), ("limit", "more")):
            tab.press(control, choice)
            tab.answered(control, choice, False, False)
            assert tab.note == (says or refused)
        # Only that, and not where the game takes no controls at all.
        tab.press("gravity", "off")
        tab.answered("gravity", "off", False, False)
        assert tab.note == refused
        tab.answered("limit", "more", False, True)
        assert tab.note == tr("sco.controls_actions_off")

    @pytest.mark.parametrize("control, choice, mode, says", [
        ("scan", "scan", "scanning", "Scanning"), ("scan", "wider", "scanning", "Scanning"),
        ("mining", "modes", "mining", "Mining"), ("mining_module", "2", "mining", "Mining"),
        *((control, next(iter(ACTIONS[control])), "salvage", "Salvage")
          for control in ACTIONS if control.startswith("salvage_"))])
    def test_one_of_another_operator_mode_says_which(self, tab, control, choice, mode, says):
        """Scan is on the Mining page, and the game has it in Scanning alone."""
        for doing_now, line in (("combat", f"You need to be in {says} mode."),
                                (mode, tr("sco.controls_refused"))):
            tab.show_ship(player=doing(doing_now))
            tab.press(control, choice)
            assert tab.sent.pop() == (control, choice)      # the game is asked all the same
            tab.answered(control, choice, False, False)
            assert tab.note == line
            tab.now += 1

    def test_the_next_ship_may_have_guns(self, tab):
        """What the last one was in goes with it."""
        for there, back in ((["combat"], "combat"), (["flight"], "flight"), ([], "combat")):
            tab.walk()
            for mode in (*there, "salvage"):
                tab.show_ship(player=doing(mode))
            tab.sent.clear()
            tab.click("operator", "salvage")
            assert tab.sent == [("operator", back)]

    def test_a_refusal_puts_the_ships_own_back_and_says_so_for_a_while(self, tab):
        tab.click("gear", "down")
        assert tab.look("gear") == "up down*"
        tab.answered("gear", "down", False, False)
        assert tab.look("gear") == "up* down"
        assert tab.note == "The game refused that. Try again in a moment."
        assert tab._note_timer.isActive()
        tab._note_timer.timeout.emit()
        assert tab.note == ""
        # And it goes with the next press.
        tab.click("gear", "down")
        tab.answered("gear", "down", False, False)
        tab.click("lights", "on")
        assert tab.note == "" and tab.look("lights") == "off on*"

    def test_the_games_own_option_off_says_where_it_is(self, tab):
        tab.click("gear", "down")
        tab.answered("gear", "down", False, True)
        assert tab.note == (
            'The game isn\'t taking controls. Enable "Game Telemetry Actions" in the game\'s '
            "Options -> COMMS, FOIP, VR & HEAD TRACKING.")

    def test_one_the_feed_says_nothing_of(self, tab):
        """An emote or a mining module: taken, there is nothing to show."""
        tab.walk()
        tab.click("emote", "wave")
        tab.answered("emote", "wave", True, False)
        assert tab.sent == [("emote", "wave")] and tab.note == ""
        assert not tab.button("emote", "wave").isCheckable()
        tab.answered("emote", "wave", False, False)
        assert tab.note == tr("sco.controls_refused")
        tab.answered("emote", "wave", False, True)
        assert tab.note == tr("sco.controls_actions_off")

    @pytest.mark.parametrize("off, says", [(False, "sco.controls_refused"),
                                           (True, "sco.controls_actions_off")])
    def test_a_press_nothing_comes_of(self, tab, off, says):
        """The game said OK, and the ship did nothing (it has no such mode, or
        the option is off and the game does not say)."""
        tab.click("operator", "mining")
        tab.answered("operator", "mining", True, off)
        assert "mining*" in tab.look("operator")
        assert tab.shows() == SHIP_CONTROLS                 # Mining's own wait for the ship
        tab.now += CHANGE_WAIT_S - 0.1
        tab.show_ship()
        assert "mining*" in tab.look("operator") and tab.note == ""
        tab.now += 0.2
        tab.show_ship()
        assert "combat*" in tab.look("operator") and tab.note == tr(says)

    def test_a_feed_that_stands_still_gives_up_too(self, tab):
        """The tab's own timer looks at the clock, with no new frame."""
        tab.click("gear", "down")
        assert tab._wait_timer.isActive()
        tab.now += 1
        tab.click("lights", "on")
        tab.now += CHANGE_WAIT_S - 0.5
        tab._wait_timer.timeout.emit()
        assert tab.look("gear") == "up* down" and tab.note == tr("sco.controls_refused")
        assert tab.look("lights") == "off on*" and tab._wait_timer.isActive()

    def test_getting_in_or_out_leaves_nothing_behind(self, tab):
        tab.click("gear", "down")
        tab.answered("gear", "down", False, False)
        tab.click("lights", "on")
        tab._say("an old line")
        tab.walk()
        assert tab.note == ""
        tab.show_ship()
        assert tab.look("lights") == "off* on"

    def test_nothing_but_a_press_sends_anything(self, tab):
        """Not a new frame, a language, a theme, a status or a timer."""
        for n in range(60):
            tab.now += 0.3
            tab.show_ship(gear=("retracted", "deploying", "deployed", "retracting")[n % 4],
                          master_mode=("scm", "nav")[n // 2 % 2], master_spooled=bool(n % 3),
                          lights_on=bool(n % 2), power=powered(weapons=bool(n % 5)),
                          player=doing(list(ACTIONS["operator"])[n % 7]))
            if n % 10 == 0:
                tab.walk()
        for timer in (tab._note_timer, tab._wait_timer):
            timer.timeout.emit()
        tab.apply_colors(OverlayColors.for_theme("drake"))
        for language in ("german", "english"):
            i18n.set_language(language)
            tab.retranslate_ui()
        for status in (STATUS_OFF, STATUS_WAITING, STATUS_LIVE):
            tab.set_status(status)
        tab.show_ship(ship=None, player=None)
        tab.answered("gear", "down", True, False)
        tab.show_ship()
        assert tab.sent == []

    def test_a_tablet_hears_of_what_changed_and_of_nothing_else(self, tab):
        """``changed`` is what has the page read again."""
        before = tab.changes
        tab.show_ship(speed=250.0)
        tab.show_ship(speed=251.0)
        assert tab.changes == before
        for change in (lambda: tab.click("lights", "on"),
                       lambda: tab.answered("lights", "on", False, False),
                       lambda: tab._note_timer.timeout.emit(),
                       lambda: tab.show_ship(gear="deploying"),
                       lambda: tab.show_ship(player=doing("mining")), tab.walk,
                       lambda: tab.set_status(STATUS_OFF)):
            before = tab.changes
            change()
            assert tab.changes > before

    def test_the_line_shows_wherever_the_tab_is_scrolled_to(self, qapp, english_ui):
        """Salvage is taller than the drawer: the line is under what scrolls."""
        drawer = BlueprintDrawer()
        drawer.show()
        drawer.open_section(CONTROLS_TAB)
        section = drawer.controls
        drawer.set_telemetry(STATUS_LIVE, TelemetrySnapshot(SHIP, doing("salvage")))
        qapp.processEvents()
        assert section._scroll.verticalScrollBar().maximum() > 0
        button = section._buttons["operator"]["quantum"]
        at = button.mapTo(section, button.rect().topLeft())
        button.click()
        qapp.processEvents()
        assert section.note and section._note.isVisible()
        assert not section._note.visibleRegion().isEmpty()
        assert section._note.geometry().bottom() <= section.height()
        # And nothing moved under the pointer.
        assert button.mapTo(section, button.rect().topLeft()) == at
        drawer.hide()
        drawer.deleteLater()


# -- the drawer and the focus ---------------------------------------------------------

class TestTheDrawer:
    def test_the_tab_sits_after_player(self):
        names = list(SECTION_ICONS)
        assert names[names.index("player") + 1] == CONTROLS_TAB
        assert not SECTION_ICONS[CONTROLS_TAB]().isEmpty()

    @pytest.mark.parametrize("position", ["middle_right", "middle_left", "top_center",
                                          "bottom_center", "bottom_right"])
    def test_every_tab_shows_wherever_the_drawer_docks(self, qapp, tmp_profile, position):
        """With this one they are longer than an upright panel is wide."""
        drawer = BlueprintDrawer()
        drawer.set_open_size(sco_overlay.DrawerSize(center_lies=False))
        drawer.set_sections(SECTION_ICONS)
        drawer.set_position(position)
        drawer.show_docked()
        drawer.open_section(CONTROLS_TAB)
        qapp.processEvents()
        handle, panel = drawer._handle.geometry(), drawer._panel.geometry()
        assert drawer.rect().contains(handle) and drawer.rect().contains(panel)
        assert panel.width() == sco_overlay.DRAWER_PANEL_WIDTH
        if handle.width() > handle.height():
            assert abs(handle.center().x() - panel.center().x()) <= 1
        drawer.hide()
        drawer.deleteLater()

    def test_it_takes_the_feed_and_hands_a_press_on(self, qapp, english_ui):
        drawer = BlueprintDrawer()
        pressed = []
        drawer.control_pressed.connect(lambda *press: pressed.append(press))
        drawer.set_telemetry(STATUS_LIVE, TelemetrySnapshot(SHIP, PLAYER))
        assert drawer.controls.message == ""
        drawer.controls._buttons["gear"]["down"].click()
        assert pressed == [("gear", "down")]
        drawer.deleteLater()

    @pytest.mark.parametrize("in_front, was_in_front, waits", [
        (True, 77, True),           # the click took the game's focus
        (True, 5, False),           # another program's window, not the game
        (True, 0, False),
        (False, 77, False),         # the player clicked back into the game
    ])
    @pytest.mark.parametrize("detached", [False, True])
    def test_the_game_has_the_focus_back_before_the_press_goes_out(
            self, qapp, monkeypatch, detached, in_front, was_in_front, waits):
        """As soon as the mouse button is let go, and no later: a button still
        down would hand the game a release without its press."""
        overlay = sco_overlay.ScoOverlay()
        overlay._hotkey = MagicMock()
        window = QWidget() if detached else overlay.drawer
        monkeypatch.setattr(window, "isActiveWindow", lambda: in_front)
        if detached:
            window.taken_from = was_in_front
            monkeypatch.setattr(overlay.drawer, "windows", lambda: [overlay.drawer, window])
        else:
            overlay._focus_before_drawer = was_in_front
        held, order = [True], []
        monkeypatch.setattr(sco_overlay, "_mouse_button_held", lambda: held[0])
        monkeypatch.setattr(sco_overlay, "is_game_window", lambda hwnd: hwnd == 77)
        monkeypatch.setattr(sco_overlay, "give_focus_back",
                            lambda hwnd: order.append(hwnd) or True)
        overlay.control_pressed.connect(lambda *press: order.append(press))
        overlay.drawer.control_pressed.emit("gear", "down")
        if not waits:
            assert order == [("gear", "down")]
            return
        assert not pump_until(lambda: order, 0.1)
        overlay.drawer.control_pressed.emit("lights", "on")         # a second one meanwhile
        held[0] = False
        assert overlay._held_timer.interval() == sco_overlay.CONTROL_RELEASE_MS <= 10
        assert pump_until(lambda: len(order) == 3)
        assert order == [77, ("gear", "down"), ("lights", "on")]

    @pytest.fixture
    def flying(self, qapp, english_ui, tmp_profile, monkeypatch):
        """The overlay with a ship on the drawer's tab, a click on which took
        the focus from the game (77), and what was done about it."""
        overlay = sco_overlay.ScoOverlay()
        overlay.drawer.set_telemetry(STATUS_LIVE, TelemetrySnapshot(SHIP, PLAYER))
        overlay._focus_before_drawer = 77
        overlay.done, overlay.held = [], [False]
        monkeypatch.setattr(overlay.drawer, "isActiveWindow", lambda: True)
        monkeypatch.setattr(sco_overlay, "_mouse_button_held", lambda: overlay.held[0])
        monkeypatch.setattr(sco_overlay, "is_game_window", lambda hwnd: hwnd == 77)
        monkeypatch.setattr(sco_overlay, "give_focus_back",
                            lambda hwnd: overlay.done.append(hwnd) or True)
        overlay.control_pressed.connect(lambda *press: overlay.done.append(press))
        yield overlay
        overlay._held_timer.stop()

    @pytest.mark.parametrize("control, choice, sent", [
        ("gear", "down", [("gear", "down")]),
        ("operator", "quantum", []),            # it needs NAV mode: only the line
        ("gear", "up", []),                     # what the ship is on
        ("greyed", "", []),                     # one the ship does not have
        ("beside", "", []),                     # beside the buttons
        ("bar", "", []),                        # the scroll bar
        ("bar again", "", []),                  # and the second of two quick clicks there
    ])
    def test_the_game_gets_its_focus_back_whatever_was_clicked(
            self, flying, control, choice, sent):
        """Or it would hear no key until the player clicks it."""
        section = flying.drawer.controls
        if choice:
            section._buttons[control][choice].click()
        elif control == "greyed":
            flying.drawer.set_telemetry(STATUS_LIVE, TelemetrySnapshot(
                replace(SHIP, gear=None), PLAYER))
            button = section._buttons["gear"]["down"]
            assert not button.isEnabled()
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        else:
            target = section._scroll.verticalScrollBar() if "bar" in control else section
            QApplication.sendEvent(target, QMouseEvent(
                QEvent.Type.MouseButtonDblClick if control == "bar again"
                else QEvent.Type.MouseButtonPress, QPointF(2, 2), QPointF(2, 2),
                Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier))
        assert pump_until(lambda: len(flying.done) == 1 + len(sent))
        assert flying.done == [77, *sent]
        assert not pump_until(lambda: len(flying.done) > 1 + len(sent), 0.1)

    def test_a_tablets_tap_leaves_the_focus_alone(self, flying):
        """The player may be typing in the drawer's search box."""
        flying.drawer.controls.by_tablet = True
        for control, choice in (("gear", "down"), ("operator", "quantum")):
            flying.drawer.controls._buttons[control][choice].click()
        assert flying.done == [("gear", "down")]
        assert not pump_until(lambda: len(flying.done) > 1, 0.1)

    def test_by_way_of_another_window_of_the_overlay(self, flying, monkeypatch):
        """A tab dragged out of the drawer takes the focus from the drawer,
        which took it from the game, and the other way round."""
        drawer = flying.drawer
        assert drawer.detach_section(CONTROLS_TAB, QRect(40, 40, 320, 400))
        [_drawer, window] = drawer.windows()
        monkeypatch.setattr(drawer, "isActiveWindow", lambda: False)
        monkeypatch.setattr(window, "isActiveWindow", lambda: True)
        window.taken_from = int(drawer.winId())
        drawer.controls._buttons["gear"]["down"].click()
        assert pump_until(lambda: flying.done == [77, ("gear", "down")])
        # Two of ours that took it from each other end the search.
        flying._focus_before_drawer = int(window.winId())
        assert flying._game_behind(window) == 0
        # The app's own window is none of them.
        other = QWidget()
        window.taken_from = int(other.winId())
        assert flying._game_behind(window) == 0
        drawer.attach_section(CONTROLS_TAB)

    def test_a_press_held_back_never_goes_out_with_a_later_one(self, flying):
        section = flying.drawer.controls
        flying.held[0] = True
        section._buttons["gear"]["down"].click()
        assert flying._held_presses and not pump_until(lambda: flying.done, 0.05)
        flying.stop()                                       # the overlay is switched off
        flying.held[0] = False
        assert not pump_until(lambda: flying.done, 0.1) and flying._held_presses == []
        # The tab's own window went while the button was held: the press still goes.
        gone = QWidget()
        flying._held_presses, flying._focus_owed = [("lights", "on")], (gone, 77)
        sip.delete(gone)
        flying._let_the_presses_go()
        assert flying.done == [("lights", "on")] and flying._held_presses == []

    def test_a_button_held_down_does_not_keep_a_press_for_good(self, qapp, monkeypatch):
        overlay = sco_overlay.ScoOverlay()
        monkeypatch.setattr(overlay.drawer, "isActiveWindow", lambda: True)
        monkeypatch.setattr(sco_overlay, "_mouse_button_held", lambda: True)
        monkeypatch.setattr(sco_overlay, "is_game_window", lambda hwnd: True)
        monkeypatch.setattr(sco_overlay, "give_focus_back", lambda hwnd: True)
        monkeypatch.setattr(sco_overlay, "HAND_BACK_WAIT_MS", 50)
        overlay._focus_before_drawer, sent = 77, []
        overlay.control_pressed.connect(lambda *press: sent.append(press))
        overlay.drawer.control_pressed.emit("gear", "down")
        assert pump_until(lambda: sent == [("gear", "down")], 2.0)

    def test_a_detached_tab_knows_whose_focus_it_took(self, qapp, english_ui, monkeypatch):
        """Over the game or as a window on another screen, where only a press
        on this tab gives the focus back."""
        drawer = BlueprintDrawer()
        assert drawer.windows() == [drawer]
        assert drawer.detach_section(CONTROLS_TAB, QRect(40, 40, 320, 400))
        [_drawer, window] = drawer.windows()
        assert window is not drawer and window.taken_from == 0
        monkeypatch.setattr(sco_detach, "foreground_window", lambda: 77)
        for floating in (False, True):
            window.taken_from = window._hand_back_to = 0
            window.floating = floating
            _native(window, sco_overlay.WM_MOUSEACTIVATE)
            assert window.taken_from == 77 and window._hand_back_to == 77 * floating
        drawer.deleteLater()

    @pytest.fixture
    def in_game(self, flying, game, monkeypatch):
        """*flying*, with the main window's own steps between the drawer and the
        reader, which reads *game*."""
        assert game.port != 2942                            # the game's own
        monkeypatch.setattr(sc_telemetry, "TELEMETRY_ADDRESS", f"127.0.0.1:{game.port}")
        monkeypatch.setattr(user_cfg, "set_telemetry_in_installed_channels", lambda on: [])
        AppSettings.set_sco_game_controls(True)
        window = MagicMock()
        window._telemetry_worker = window._telemetry_snapshot = None
        for name in ("_sync_telemetry_reader", "_stop_telemetry_reader", "_on_telemetry_status",
                     "_on_telemetry_state", "_press_game_control", "_on_game_control_answered"):
            setattr(window, name, MethodType(getattr(MainWindow, name), window))
        window.option_off = False
        window._game_actions_off = lambda source: window.option_off
        window._telemetry_passphrases = lambda: [("LIVE", game.passphrase)]
        window._sco_drawer = lambda: flying.drawer
        window._show_telemetry = lambda: flying.drawer.set_telemetry(
            window._telemetry_status, window._telemetry_snapshot)
        flying.control_pressed.connect(window._press_game_control)
        window._sync_telemetry_reader()
        worker = window._telemetry_worker
        assert pump_until(lambda: flying.drawer.controls.face == "ship"
                          and window._telemetry_snapshot is not None)
        yield window
        window._stop_telemetry_reader(wait=True)
        QCoreApplication.processEvents()
        assert worker.isFinished()

    def test_a_press_goes_all_the_way_to_the_game_and_back(self, flying, in_game, game):
        section = flying.drawer.controls
        flying.held[0] = True
        section._buttons["gear"]["down"].click()
        assert section.showing("gear") == "down"
        # Not while the mouse button is down, and none of that is the ship's time.
        assert not pump_until(lambda: game.pressed or flying.done, 0.1)
        assert section._waiting["gear"].since is None
        flying.held[0] = False
        assert pump_until(lambda: game.pressed == ["v_deploy_landing_system"])
        assert flying.done == [77, ("gear", "down")]
        assert pump_until(lambda: not section._waiting)
        assert section.showing("gear") == "down" and section.note == ""
        assert in_game._telemetry_snapshot.ship.gear in ("deploying", "deployed")
        # On foot too.
        game.in_ship = False
        assert pump_until(lambda: section.face == "foot")
        section._buttons["emote"]["wave"].click()
        assert pump_until(lambda: game.pressed[1:] == ["emote_wave"])

    def test_nothing_more_is_sent_once_they_are_switched_off(self, flying, in_game, game):
        """The game was not ready for a press, and before it was asked again the player took the
        tick off Enable game controls."""
        later = []
        in_game._telemetry_worker._later = lambda _s, what, *args: later.append((what, args))
        game.first = [3]
        flying.drawer.controls._buttons["gear"]["down"].click()
        assert pump_until(lambda: later)
        AppSettings.set_sco_game_controls(False)
        what, args = later.pop()
        what(*args)
        assert not pump_until(lambda: game.pressed[1:], 0.3)
        AppSettings.set_sco_game_controls(True)             # the same with them on
        what(*args)
        assert pump_until(lambda: len(game.pressed) == 2)

    @pytest.mark.parametrize("off, says", [(False, "sco.controls_refused"),
                                           (True, "sco.controls_actions_off")])
    @pytest.mark.parametrize("refuses", [True, False])
    def test_and_so_does_a_no(self, flying, in_game, game, refuses, off, says):
        """Whether the game says it, or says OK and does nothing."""
        section, in_game.option_off = flying.drawer.controls, off
        game.status, game.deaf = 5 if refuses else None, True
        section._buttons["lights"]["on"].click()
        assert pump_until(lambda: game.pressed == ["v_lights_on"])
        if not refuses:
            assert pump_until(lambda: section._waiting["lights"].answered)
            assert section.showing("lights") == "on" and section.note == ""
            section._clock = lambda: time.monotonic() + CHANGE_WAIT_S
        assert pump_until(lambda: section.note == tr(says))
        assert section.showing("lights") == "off"


# -- the window between them ------------------------------------------------------------

class TestTheWindow:
    def _window(self, worker):
        window = MagicMock()
        window._telemetry_worker = worker
        window._on_game_control_answered = (
            lambda *answer: MainWindow._on_game_control_answered(window, *answer))
        return window

    def test_a_press_goes_to_the_reader_only_with_the_switch_on(self, settings):
        worker = MagicMock()
        window = self._window(worker)
        MainWindow._press_game_control(window, "gear", "down")
        worker.press_control.assert_not_called()                        # off by default
        answered = window._sco_drawer.return_value.controls.answered
        answered.assert_called_once_with("gear", "down", False, False)
        settings.set_sco_game_controls(True)
        MainWindow._press_game_control(window, "gear", "down")
        worker.press_control.assert_called_once_with("gear", "down")
        assert answered.call_count == 1

    def test_with_no_reader_the_tab_hears_no(self, settings):
        settings.set_sco_game_controls(True)
        window = self._window(None)
        MainWindow._press_game_control(window, "gear", "down")
        window._sco_drawer.return_value.controls.answered.assert_called_once_with(
            "gear", "down", False, False)

    def test_an_answer_from_a_reader_that_was_let_go_is_dropped(self, settings):
        window = self._window(MagicMock())
        MainWindow._on_game_control_answered(window, MagicMock(), "gear", "down", True, False)
        window._sco_drawer.return_value.controls.answered.assert_not_called()
        window._sco_drawer.return_value = None                          # the overlay went
        MainWindow._on_game_control_answered(window, window._telemetry_worker, "gear", "down",
                                             True, False)

    @pytest.mark.parametrize("controls, its_tab, shown", [
        (False, True, False), (True, True, True), (True, False, False)])
    def test_the_drawer_has_the_tab_only_with_the_switch_on(self, settings, controls, its_tab,
                                                            shown):
        """Whatever the tab's own switch says: a settings backup carries that
        one to another PC, and never this one."""
        settings.set_sco_game_controls(controls)
        settings.set_sco_option(CONTROLS_SWITCH, its_tab)
        settings.set_sco_tablet_controls(True)
        window = MagicMock()
        MainWindow._apply_sco_options(window)
        [options] = window._sco_overlay.set_options.call_args.args
        assert options[CONTROLS_SWITCH] is shown
        window._sco_overlay.drawer.set_controls_allowed.assert_called_once_with(controls, True)


# -- the two switches ---------------------------------------------------------------------

@pytest.fixture
def overlay_tab(qapp, english_ui, settings):
    tab = OverlayTab()
    yield tab
    tab.hide()
    tab.deleteLater()


class TestTheSwitches:
    def test_both_start_off_and_stay_on_this_pc(self, settings):
        assert not settings.get_sco_game_controls() and not settings.get_sco_tablet_controls()
        settings.set_sco_game_controls(True)
        settings.set_sco_tablet_controls(True)
        own = {settings.SCO_GAME_CONTROLS, settings.SCO_TABLET_CONTROLS}
        assert own <= settings.PROFILE_EXCLUDE_KEYS
        for shared in (settings.export_all_values(), settings.smart_sync_settings_values()):
            assert not own & set(shared)

    def test_turning_it_on_saves_it_and_brings_its_tab(self, overlay_tab, settings):
        changed = []
        overlay_tab.options_changed.connect(
            lambda: changed.append((settings.get_sco_game_controls(),
                                    settings.get_sco_option(CONTROLS_SWITCH))))
        overlay_tab._read_telemetry.setChecked(True)
        changed.clear()
        overlay_tab._game_controls.setChecked(True)
        assert changed[-1] == (True, True) and overlay_tab._checks[CONTROLS_SWITCH].isChecked()
        assert CONTROLS_TAB in overlay_tab._picture._tabs
        # The tab can go while the controls stay on, and off keeps its tick.
        overlay_tab._checks[CONTROLS_SWITCH].setChecked(False)
        assert settings.get_sco_game_controls() and CONTROLS_TAB not in overlay_tab._picture._tabs
        overlay_tab._checks[CONTROLS_SWITCH].setChecked(True)
        overlay_tab._game_controls.setChecked(False)
        assert not settings.get_sco_game_controls()
        assert overlay_tab._checks[CONTROLS_SWITCH].isChecked()
        assert CONTROLS_TAB not in overlay_tab._picture._tabs            # the drawer has none
        # A new tab reads them back.
        assert not OverlayTab()._game_controls.isChecked()

    def test_the_row_says_what_it_needs(self, overlay_tab):
        """Telemetry and the controls both: the link names the one to turn on
        and goes to it."""
        overlay_tab.resize(1600, 900)
        overlay_tab.show()
        link, place = (overlay_tab._telemetry_links[CONTROLS_SWITCH],
                       overlay_tab._places[CONTROLS_SWITCH])
        assert link.text() == "Requires game controls" and link.isVisible()
        assert not place.isVisible() and not overlay_tab._game_controls.isEnabled()
        overlay_tab._read_telemetry.setChecked(True)
        assert link.isVisible() and overlay_tab._game_controls.isEnabled()
        link.click()
        assert overlay_tab._telemetry_box.is_open() and overlay_tab._game_controls.isVisible()
        overlay_tab._game_controls.setChecked(True)
        assert place.isVisible() and not link.isVisible()
        overlay_tab._read_telemetry.setChecked(False)
        assert link.text() == "Requires game telemetry" and link.isVisible()
        # Greyed with telemetry off, and kept.
        assert not overlay_tab._game_controls.isEnabled() and overlay_tab._game_controls.isChecked()

    def test_the_tablets_own_needs_both_boxes(self, overlay_tab, settings):
        box, asked = overlay_tab.tablet_box, []
        overlay_tab.options_changed.connect(
            lambda: asked.append(settings.get_sco_tablet_controls()))
        assert not box.controls_switch.isEnabled()
        box.switch.setChecked(True)
        assert not box.controls_switch.isEnabled()                       # no game controls yet
        overlay_tab._read_telemetry.setChecked(True)
        overlay_tab._game_controls.setChecked(True)
        assert box.controls_switch.isEnabled() and not box.controls_switch.isChecked()
        asked.clear()
        box.controls_switch.setChecked(True)
        assert asked == [True]                                           # and the drawer hears
        overlay_tab._game_controls.setChecked(False)
        assert not box.controls_switch.isEnabled() and box.controls_switch.isChecked()
        overlay_tab._game_controls.setChecked(True)
        box.switch.setChecked(False)
        assert not box.controls_switch.isEnabled()

    def test_the_words(self, overlay_tab):
        assert overlay_tab._game_controls.text() == "Enable game controls"
        assert overlay_tab.tablet_box.controls_switch.text() == (
            "Enable game controls on the tablet view")
        i18n.set_language("german")
        overlay_tab.retranslate_ui()
        assert overlay_tab._game_controls.text() == "Spielsteuerung aktivieren"
        assert overlay_tab.tablet_box.controls_hint.text() == tr("overlay.tablet_controls_hint")
        assert overlay_tab._telemetry_links[CONTROLS_SWITCH].text() == tr("overlay.needs_controls")


# -- the documents -------------------------------------------------------------------------

def _ui(language) -> dict:
    return json.loads((REPO / f"languages/{language}/ui.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_documents_name_both_switches_as_the_tab_does(language):
    """Legal and Help on each, the FAQ and About on the first: what is sent,
    when, and what the game itself has to allow."""
    folder = REPO / "docs" if language == "english" else REPO / "languages" / language
    overlay = _ui(language)["overlay"]
    controls, tablet = (f"**{overlay[key].get('ht') or overlay[key]['at']}**"
                        for key in ("game_controls", "tablet_controls"))
    text = {name: (folder / f"{name}.md").read_text(encoding="utf-8")
            for name in ("LEGAL", "HELP", "FAQ", "ABOUT")}
    assert all(controls in words for words in text.values())
    assert tablet in text["LEGAL"] and tablet in text["HELP"]
    assert "**Game Telemetry Actions**" in text["LEGAL"]
    assert text["HELP"].count("**Game Telemetry Actions**") == 2
    assert text["HELP"].count(overlay["tablet_view"].get("ht") or overlay["tablet_view"]["at"]) == 2
