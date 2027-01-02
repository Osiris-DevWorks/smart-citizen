"""The player's own keys for Safe Citizen's escape steps and its helmet
reminder (5.0.0). Qt-free and read only.

Star Citizen keeps the keys a player changed in the channel's
``actionmaps.xml``, beside ``attributes.xml`` (``game_profile``): one
``<action name="...">`` with a ``<rebind input="kb1_lalt+b"/>`` for each
binding, keyboard, mouse, joystick or gamepad. A key never changed is not in
the file, so ``DEFAULT_KEYS`` gives the game's own keyboard default for each
step. Nothing here reads the game's memory or the keyboard.
"""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

ACTIONMAPS = Path("USER", "Client", "0", "Profiles", "default", "actionmaps.xml")

# The game's actions behind each step, the first bound one wins.
STEP_BINDINGS = {
    "quantum": ("v_toggle_qdrive_engagement",),
    "noise": ("v_weapon_countermeasure_noise_launch", "v_weapon_launch_countermeasure_noise"),
    "power": ("v_power_set_off", "v_power_toggle"),
}
# The game's keyboard defaults for them (B is held for quantum).
DEFAULT_KEYS = {"quantum": "B", "noise": "H", "power": "U"}
# The helmet's Equip Helmet (Toggle) and its default. Any other action whose
# name holds "helmet" counts too, but not one for its light or visor.
HELMET_BINDINGS = ("toggle_helmet", "pc_toggle_helmet", "v_toggle_helmet", "equip_helmet_toggle")
DEFAULT_HELMET_KEY = "Left Alt + H"
_NOT_THE_HELMET = ("light", "visor", "lamp")

# Key names as the game writes them, and as a player reads them.
_KEY_NAMES = {
    "lalt": "Left Alt", "ralt": "Right Alt", "lctrl": "Left Ctrl", "rctrl": "Right Ctrl",
    "lshift": "Left Shift", "rshift": "Right Shift", "space": "Space", "enter": "Enter",
    "tab": "Tab", "backspace": "Backspace", "escape": "Esc", "insert": "Insert",
    "delete": "Delete", "home": "Home", "end": "End", "pgup": "Page Up", "pgdn": "Page Down",
    "up": "Up", "down": "Down", "left": "Left", "right": "Right", "capslock": "Caps Lock",
    "minus": "-", "equals": "=", "comma": ",", "period": ".", "slash": "/",
    "backslash": "\\", "semicolon": ";", "apostrophe": "'", "lbracket": "[",
    "rbracket": "]", "grave": "`",
}
_DEVICES = {"js": "Joystick", "gp": "Gamepad", "mo": "Mouse"}


def key_text(binding: str) -> str:
    """A binding as the game writes it (``kb1_lalt+b``, ``js2_button4``) in
    words (``Left Alt + B``, ``Joystick 2 button 4``); "" for none."""
    binding = (binding or "").strip()
    if "_" not in binding:
        return ""
    device, _, keys = binding.partition("_")
    keys = keys.strip()
    if not keys:
        return ""
    kind, number = device[:2], device[2:]
    if kind == "kb":
        parts = []
        for key in keys.split("+"):
            key = key.strip().lower()
            if key.startswith("np_"):
                parts.append(f"Numpad {key[3:].upper()}")
            else:
                parts.append(_KEY_NAMES.get(key, key.upper() if len(key) <= 3 else key.title()))
        return " + ".join(part for part in parts if part)
    if kind in _DEVICES:
        name = keys.replace("button", "button ").replace("mouse", "button ").strip()
        return f"{_DEVICES[kind]} {number} {name}".replace("  ", " ")
    return ""


def read_bindings(path: Path) -> dict[str, list[str]]:
    """Every action in an actionmaps.xml with its bindings as written,
    ``{}`` for a file that is not there or cannot be read."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as error:
        if not isinstance(error, FileNotFoundError):
            logger.info(f"Safe Citizen: could not read the key bindings ({error})")
        return {}
    found: dict[str, list[str]] = {}
    for action in root.iter("action"):
        name = action.get("name")
        if not name:
            continue
        for rebind in action.iter("rebind"):
            value = (rebind.get("input") or "").strip()
            if value and not value.endswith("_ "):
                found.setdefault(name, []).append(value)
    return found


def step_keys(channel_dir: Optional[Path]) -> dict[str, tuple[str, bool]]:
    """Each step's key in words and whether it is the game's default
    (``(text, True)``), from *channel_dir*'s actionmaps.xml. A step whose
    actions are bound only off the keyboard shows that binding."""
    bindings = _bindings(channel_dir)
    return {step: _first_key(bindings, actions, DEFAULT_KEYS[step])
            for step, actions in STEP_BINDINGS.items()}


def helmet_key(channel_dir: Optional[Path]) -> tuple[str, bool]:
    """The helmet's key in words and whether it is the game's default, as
    ``step_keys`` gives a step's."""
    bindings = _bindings(channel_dir)
    others = sorted(name for name in bindings if "helmet" in name.lower()
                    and name not in HELMET_BINDINGS
                    and not any(word in name.lower() for word in _NOT_THE_HELMET))
    return _first_key(bindings, HELMET_BINDINGS + tuple(others), DEFAULT_HELMET_KEY)


def _bindings(channel_dir: Optional[Path]) -> dict[str, list[str]]:
    return read_bindings(Path(channel_dir) / ACTIONMAPS) if channel_dir else {}


def _first_key(bindings: dict, actions: tuple, default: str) -> tuple[str, bool]:
    """The first of *actions*' bindings in words, or (*default*, True)."""
    texts = [key_text(value) for action in actions for value in bindings.get(action, ())]
    texts = [text for text in texts if text]
    return (texts[0], False) if texts else (default, True)
