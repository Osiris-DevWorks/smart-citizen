"""Manages Star Citizen user.cfg file for language and other settings."""
import logging
import re
from pathlib import Path

from src.utils.install_scanner import USER_CFG_FILE
from src.utils.settings import AppSettings, SC_LANGUAGE_IDS

logger = logging.getLogger(__name__)

# Match any ``g_language`` assignment regardless of spacing, case, or value.
# SC's user.cfg parser is lenient: ``g_language=english``, ``G_Language =
# English``, and ``g_language = "english"`` are all valid. The previous
# exact-string check missed those and appended a duplicate line on every
# apply, which is the bug this regex fixes.
_LANGUAGE_KEY_RE = re.compile(r"^\s*g_language\s*=", re.IGNORECASE)
_LANGUAGE_KV_RE = re.compile(
    r'^\s*g_language\s*=\s*"?([^";\r\n]+?)"?\s*(?:[;#].*)?$',
    re.IGNORECASE,
)


def get_user_cfg_language(channel_path: str | Path | None = None) -> str | None:
    """Read user.cfg's current g_language value, without modifying anything.

    Returns None if the channel path/user.cfg is missing or unreadable, or
    no g_language line is present. Pure read -- unlike ensure_user_cfg_
    language, which also writes. Used by the already-applied check
    (_compute_already_applied in main_window.py, #398 review): switching
    language in the UI never touches user.cfg, so the merged file content
    can match while the game's user.cfg still points at another language.
    """
    if channel_path is None:
        channel_path = AppSettings.get_game_install_path()
    if not channel_path:
        return None
    user_cfg_path = Path(channel_path) / USER_CFG_FILE
    if not user_cfg_path.exists():
        return None
    try:
        content = user_cfg_path.read_text(encoding="utf-8")
    except Exception:
        return None
    for line in content.splitlines():
        if _LANGUAGE_KEY_RE.match(line):
            match = _LANGUAGE_KV_RE.match(line)
            return match.group(1).strip() if match else None
    return None


def ensure_user_cfg_language(language: str | None = None) -> bool:
    """Ensure Star Citizen's user.cfg has the correct g_language setting.

    Uses *language* if provided, otherwise reads :meth:`AppSettings.get_selected_language`.
    Creates the file if absent, adds the key if missing, or updates it if
    the existing value differs from the desired language.

    Returns:
        True if successful, False if the channel's install dir isn't
        accessible (channel not installed, path misconfigured, etc.).
    """
    if language is None:
        language = AppSettings.get_selected_language()

    language = SC_LANGUAGE_IDS.get(language, language)

    channel_path = AppSettings.get_game_install_path()
    if not channel_path:
        logger.warning("Game install path not configured — skipping user.cfg setup")
        return False

    channel_dir = Path(channel_path)
    if not channel_dir.exists():
        logger.warning(
            f"{AppSettings.get_active_channel()} directory not found at {channel_dir} "
            f"— skipping user.cfg setup"
        )
        return False

    user_cfg_path = channel_dir / USER_CFG_FILE
    language_line = f"g_language = {language}"

    try:
        if not user_cfg_path.exists():
            logger.info(f"Creating user.cfg at {user_cfg_path}")
            user_cfg_path.write_text(language_line + "\n", encoding="utf-8")
            logger.info(f"Created user.cfg with '{language_line}'")
            return True

        content = user_cfg_path.read_text(encoding="utf-8")
        existing_value: str | None = None
        for line in content.splitlines():
            if _LANGUAGE_KEY_RE.match(line):
                match = _LANGUAGE_KV_RE.match(line)
                existing_value = match.group(1).strip() if match else ""
                break

        if existing_value is not None:
            if existing_value.lower() == language.lower():
                logger.info(f"user.cfg already has g_language={language}; not modifying")
                return True
            # Update the existing line to the selected language.
            logger.info(
                f"Updating user.cfg g_language: {existing_value!r} → {language!r}"
            )
            new_lines = []
            for line in content.splitlines():
                if _LANGUAGE_KEY_RE.match(line):
                    new_lines.append(language_line)
                else:
                    new_lines.append(line)
            user_cfg_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
            return True

        logger.info(f"Adding language setting to {user_cfg_path}")
        lines = content.splitlines()
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(language_line)
        user_cfg_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        logger.info(f"Added '{language_line}' to user.cfg")
        return True
    except Exception as e:
        logger.exception(f"Failed to manage user.cfg at {user_cfg_path}: {e}")
        return False


def _cfg_key_re(key: str) -> re.Pattern:
    """A line that sets *key*, in any case and spacing, as the game reads it."""
    return re.compile(rf"^\s*{re.escape(key)}\s*=", re.IGNORECASE)


def set_telemetry_lines(user_cfg_path: str | Path, enabled: bool) -> bool:
    """Add the lines that turn on the game's telemetry feed to one user.cfg
    (#636, ``sc_telemetry.USER_CFG_LINES``), or take them out. Any line that
    sets one of those keys is replaced (on) or removed (off), so no key is
    ever set twice, and the player's other lines are kept as they are.

    Turning it on makes the file when it is missing; turning it off leaves a
    missing file alone. Returns True when the file now says what was asked
    (changed or not), False when it could not be read or written (logged at
    WARNING: a game folder the player cannot write to is theirs to fix)."""
    from src.utils.sc_telemetry import USER_CFG_LINES

    path = Path(user_cfg_path)
    patterns = [_cfg_key_re(key) for key, _ in USER_CFG_LINES]
    try:
        if not path.exists():
            if not enabled:
                return True
            content = ""
        else:
            content = path.read_text(encoding="utf-8", errors="replace")
        kept = [line for line in content.splitlines()
                if not any(pattern.match(line) for pattern in patterns)]
        if not enabled and len(kept) == len(content.splitlines()):
            return True
        while kept and not kept[-1].strip():
            kept.pop()
        if enabled:
            if kept:
                kept.append("")
            kept += [f"{key} = {value}" for key, value in USER_CFG_LINES]
        new = "\n".join(kept) + "\n" if kept else ""
        if new == content:
            return True
        path.write_text(new, encoding="utf-8")
        logger.info("%s the game telemetry lines in %s",
                    "Added" if enabled else "Removed", path)
        return True
    except OSError as error:
        logger.warning("Could not change the game telemetry lines in %s: %s", path, error)
        return False


def set_telemetry_in_installed_channels(enabled: bool, install_root: str | Path | None = None
                                        ) -> list[Path]:
    """``set_telemetry_lines`` on the user.cfg of every channel installed
    under the Star Citizen folder (LIVE, PTU, ...). Returns the files it could
    not change."""
    from src.utils.install_scanner import channel_dirs

    root = install_root if install_root is not None else AppSettings.get_sc_install_root()
    if not root:
        logger.info("No Star Citizen folder set: no user.cfg to change for telemetry")
        return []
    failed = []
    for channel_dir in channel_dirs(Path(root)):
        path = channel_dir / USER_CFG_FILE
        if not set_telemetry_lines(path, enabled):
            failed.append(path)
    return failed


def set_cfg_value(user_cfg_path: str | Path, key: str, value: str) -> bool:
    """Set one console variable in a user.cfg (Citizen Guard's Fix and Turn
    off, 5.0.0): every line that sets *key*, in any spelling, gives way to one
    ``key = value`` line at the end; the player's other lines stay. Makes the
    file when it is missing. True when the file now says so, False (logged at
    WARNING) when it could not be read or written."""
    path = Path(user_cfg_path)
    pattern = _cfg_key_re(key)
    try:
        content = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
        kept = [line for line in content.splitlines() if not pattern.match(line)]
        while kept and not kept[-1].strip():
            kept.pop()
        kept.append(f"{key} = {value}")
        new = "\n".join(kept) + "\n"
        if new != content:
            path.write_text(new, encoding="utf-8")
            logger.info("Set %s = %s in %s", key, value, path)
        return True
    except OSError as error:
        logger.warning("Could not set %s in %s: %s", key, path, error)
        return False


def set_cfg_value_in_installed_channels(key: str, value: str,
                                        install_root: str | Path | None = None) -> list[Path]:
    """``set_cfg_value`` in every installed channel's user.cfg; the files it
    could not change."""
    from src.utils.install_scanner import channel_dirs

    root = install_root if install_root is not None else AppSettings.get_sc_install_root()
    if not root:
        return []
    return [channel_dir / USER_CFG_FILE for channel_dir in channel_dirs(Path(root))
            if not set_cfg_value(channel_dir / USER_CFG_FILE, key, value)]
