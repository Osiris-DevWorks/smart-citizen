"""
generate_enhancements_ini.py
────────────────────────────
Generates enhancement-augmented INI files for use as additional sources in
SC Localization Editor.

All enhancements are sourced directly from the game's DataForge entity XML files
(extracted from Data.p4k via unp4k + unforge).  No external JSON sources.

Output files (written to OUTPUT_DIR / cache):
  ships_desc_enhancements.ini             – vehicle_Desc* entries with flight/specs data
  components_desc_enhancements.ini        – item_Desc* COOL/SHLD/POWR/QDRV with numerical data
  ship_weapons_desc_enhancements.ini      – item_Desc* ship weapon data
  fps_weapons_desc_enhancements.ini       – item_Desc* FPS weapon data, plus item_Name*
                                             FPS armor / clothing weight-class tags (#492)
                                             while the Tag Builder's Armor tag is on
  medical_consumables_enhancements.ini    – item_Desc* CureLife pens; static curated
                                             effect text, not DataForge-derived (the
                                             stock descriptions are lore-only and never
                                             state what the item actually does)

Usage:
  python scripts/generate_enhancements_ini.py [base_ini_path [dataforge_cache_dir]]
"""

import io
import json
import logging
import os
import pickle
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, NamedTuple, Optional
from lxml import etree as ET

logger = logging.getLogger(__name__)

# Tag-builder is in src.utils, which may not be on sys.path when this script
# runs as a standalone CLI from the scripts/ directory. Add the project root
# and fall through to the (now-only) defaults if the import still fails —
# keeps CLI use unchanged and the generator self-contained.
try:
    if str(PROJECT_ROOT) not in sys.path:  # type: ignore[name-defined]  # PROJECT_ROOT defined below
        pass
except NameError:
    pass
try:
    _gen_root = Path(__file__).parent.parent
    if str(_gen_root) not in sys.path:
        sys.path.insert(0, str(_gen_root))
    from src.utils.tag_builder import (
        CRAFT_USAGE_CATEGORIES, DAMAGE_LABEL_TO_MAPPING_KEY,
        DEFAULT_COMMODITY_USAGE_MAPPING, DEFAULT_COMPONENT_CLASS_MAPPING,
        DEFAULT_COMPONENT_TYPE_MAPPING, DEFAULT_TAG_CONFIGS, ElementSpec,
        SIZE_ABBREV_BY_WORD, TagConfig, USAGE_INPUT_SEP, USAGE_MAX_CODES_DEFAULT,
        abbreviate_title, cap_usage_codes, apply_mission_title, join_tag, render_route,
        render_tag, route_enabled, tag_enabled,
    )
except ImportError:  # pragma: no cover — only triggers if src/ is removed
    CRAFT_USAGE_CATEGORIES = ()  # type: ignore[assignment]
    DAMAGE_LABEL_TO_MAPPING_KEY = {}  # type: ignore[assignment]
    DEFAULT_COMMODITY_USAGE_MAPPING = {}  # type: ignore[assignment]
    DEFAULT_COMPONENT_CLASS_MAPPING = {}  # type: ignore[assignment]
    DEFAULT_COMPONENT_TYPE_MAPPING = {}  # type: ignore[assignment]
    DEFAULT_TAG_CONFIGS = {}  # type: ignore[assignment]
    ElementSpec = None  # type: ignore[assignment]
    TagConfig = None  # type: ignore[assignment]
    USAGE_INPUT_SEP = "\x1f"  # type: ignore[assignment]
    USAGE_MAX_CODES_DEFAULT = 4  # type: ignore[assignment]

    def cap_usage_codes(names, limit):  # type: ignore[misc]
        names = list(names)
        if limit <= 0 or len(names) <= limit:
            return names
        return names[:limit] + [f"+{len(names) - limit}"]
    render_tag = None  # type: ignore[assignment]
    render_route = None  # type: ignore[assignment]
    apply_mission_title = None  # type: ignore[assignment]
    abbreviate_title = None  # type: ignore[assignment]
    SIZE_ABBREV_BY_WORD = {}  # type: ignore[assignment]
    def join_tag(name, tag, placement):  # type: ignore[misc]
        if not tag:
            return name
        return f"{name} {tag}" if placement == "append" else f"{tag} {name}"
    def route_enabled(_cfg):  # type: ignore[misc]
        return False
    def tag_enabled(_cfg):  # type: ignore[misc]
        return False

# Same deferred-import pattern as tag_builder above. DataForge paths under a
# deep portable/tester install directory can exceed the 260-char MAX_PATH;
# lxml's ET.parse and pathlib's own rglob/stat raise a raw WinError 3
# ("cannot find the path specified") even though the file exists. The \\?\
# long-path prefix sidesteps it (originally added for pak_extractor.py's
# copy/cleanup step, #221) — wrapping ``forge_dir`` once in main() below
# means every path this whole module derives from it (20+ ET.parse call
# sites, 18+ rglob walks) inherits long-path safety for free.
try:
    _gen_root = Path(__file__).parent.parent
    if str(_gen_root) not in sys.path:
        sys.path.insert(0, str(_gen_root))
    from src.utils.win_paths import win_long_path
except ImportError:  # pragma: no cover — only triggers if src/ is removed
    def win_long_path(path):  # type: ignore[misc]
        return str(path)

# Same deferred-import pattern. Every file a run writes (the INIs and the
# lookup pickles) goes to a temp file beside it and is swapped in with
# os.replace, so a run cut off by a close or a crash leaves each one whole,
# old or new, instead of truncated. See src/utils/atomic_io.py. The fallback
# writes in place, as the script did before.
try:
    _gen_root = Path(__file__).parent.parent
    if str(_gen_root) not in sys.path:
        sys.path.insert(0, str(_gen_root))
    from src.utils.atomic_io import atomic_write_text, atomic_writer
except ImportError:  # pragma: no cover — only triggers if src/ is removed
    @contextmanager
    def atomic_writer(path, mode="w", *, encoding="utf-8"):  # type: ignore[misc]
        if mode == "wb":
            with open(path, "wb") as f:
                yield f
        else:
            with open(path, mode, encoding=encoding) as f:
                yield f

    def atomic_write_text(path, text, *, encoding="utf-8"):  # type: ignore[misc]
        Path(path).write_text(text, encoding=encoding)

# Same deferred-import pattern. Each loop below that reads a long list of
# XMLs takes it through open_ahead: where an antivirus checks every file as it
# is opened, the files are opened several at a time just ahead of the loop.
try:
    from src.utils.open_ahead import open_ahead
except ImportError:  # pragma: no cover — only triggers if src/ is removed
    def open_ahead(files):  # type: ignore[misc]
        return files

# Same deferred-import pattern again. blueprint_meta.py's Blueprint Tracker
# needs this exact same bp_craft_/bp_rewards_/bp_ prefix-strip when a raw
# blueprint filename shows up verbatim in mission text; sharing it here
# instead of a second hand-maintained copy means the two can't drift out of
# sync on which prefixes are known.
try:
    _gen_root = Path(__file__).parent.parent
    if str(_gen_root) not in sys.path:
        sys.path.insert(0, str(_gen_root))
    from src.utils.blueprint_meta import strip_raw_blueprint_filename_prefix
    # The [BP Complete] title tag's record of each mission's descriptions.
    from src.utils.blueprint_meta import (
        MISSION_BLUEPRINT_DESCS_FILE, write_mission_blueprint_descs,
    )
    # Event blueprints CIG files under a $templates folder (the NDB repeaters).
    from src.utils.blueprint_meta import MANUAL_BLUEPRINT_ITEMS
    # The DataForge cache layout, which pak_extractor (the module that
    # writes it) names once for every reader, and the lookup pickle folder
    # in it, whose leftover temps EnhancementsGeneratorWorker sweeps.
    from src.utils.pak_extractor import (
        DATAFORGE_ITEMS_FILE, DATAFORGE_LOOKUPS_SUBPATH, DATAFORGE_RECORDS_SUBPATH,
        DATAFORGE_TAGS_FILE,
    )
    # The items and the game's tag tree, which the extraction saves beside
    # the cache: the items hold what _scitem_facts and the wearables take
    # from each, the tags name the ships a mission's spawn tags can pick.
    from src.utils.dcb_items import load_items
    from src.utils.dcb_tags import load_tag_database, tag_paths, with_ancestors
    from src.utils.dataforge_patcher import patch_targets
    # The curated per-ore RS table and the SCO drawer's crafting index,
    # shared with the Smart Citizen Overlay (see the RS consumers below).
    from src.utils.mining_signatures import MINEABLE_RS_VALUES, ORE_SIGNATURES
    from src.utils.mining_catalog import (
        COMPENDIUM_ORE_ALIASES as _MINING_COMPENDIUM_ORE_ALIASES,
        CRAFTING_INDEX_FILE, ORDER_ITEM_MATERIAL, ORDER_UNKNOWN_MATERIAL, write_crafting_index,
    )
except ImportError:  # pragma: no cover — only triggers if src/ is removed
    ORDER_ITEM_MATERIAL, ORDER_UNKNOWN_MATERIAL = "item:", "unknown:"
    MINEABLE_RS_VALUES = {}  # type: ignore[assignment]
    ORE_SIGNATURES = {}  # type: ignore[assignment]
    _MINING_COMPENDIUM_ORE_ALIASES = {"savrilium": "savrillium"}
    CRAFTING_INDEX_FILE = None  # type: ignore[assignment]
    MISSION_BLUEPRINT_DESCS_FILE = None  # type: ignore[assignment]
    MANUAL_BLUEPRINT_ITEMS = ()  # type: ignore[assignment]
    def strip_raw_blueprint_filename_prefix(stem):  # type: ignore[misc]
        for prefix in ("bp_craft_", "bp_rewards_", "bp_"):
            if stem.lower().startswith(prefix):
                return stem[len(prefix):], True
        return stem, False

    DATAFORGE_RECORDS_SUBPATH = Path("raw") / "libs" / "foundry" / "records"
    DATAFORGE_LOOKUPS_SUBPATH = Path(".lookups")
    DATAFORGE_TAGS_FILE = "tag_database.json"
    DATAFORGE_ITEMS_FILE = "item_database.json"

    def load_items(path):  # type: ignore[misc]
        return None

    def patch_targets(patch_root):  # type: ignore[misc]
        return frozenset()

    def load_tag_database(path):  # type: ignore[misc]
        return {}

    def tag_paths(tags):  # type: ignore[misc]
        return {}

    def with_ancestors(guids, tags):  # type: ignore[misc]
        return frozenset(guids)

# ── Translated generated text (#579) ──────────────────────────────────────────
# Every label, word and sentence this script adds goes through _t(), keyed by
# its English text. main() fills _TEXT from languages/<language>/
# enhancements.json for the language it generates (src/utils/
# enhancement_text.py), so a German run writes "Max. TP" where an English run
# writes "Max HP". A text with no translation stays English, and an English
# run (or a CLI run, or a test that calls a generator directly) has an empty
# table and writes exactly what it wrote before. The app loads this script
# afresh for every run, so the table never outlives one. Only text made for
# the INIs goes through _t: log lines, cache keys and anything matched later
# (fire-mode and damage keys, mission flags, spawn buckets) stay English, and
# are looked up only where a line is written.
try:
    from src.utils.enhancement_text import load_table as _load_text_table
except ImportError:  # pragma: no cover — only triggers if src/ is removed
    def _load_text_table(language):  # type: ignore[misc]
        return {}

_TEXT: dict[str, str] = {}


def _t(text: str, **values) -> str:
    """*text* in the language being generated, English when it has no
    translation. ``{name}`` placeholders are filled from *values*."""
    out = _TEXT.get(text, text)
    return out.format(**values) if values else out


def _set_text_language(language: "str | None") -> None:
    """Load the table _t() reads for *language* (None or English: none)."""
    _TEXT.clear()
    _TEXT.update(_load_text_table(language))


# The two section labels. Code reads the English separators back (the
# _SCItem sibling copy and the stats-prepend tests), so they stay English
# until write_ini, which swaps in the translated label as each line is
# written.
_SEPARATOR_LABELS = ("--- STATS ---", "--- EFFECT ---")


def _localize_separators(value: str) -> str:
    for label in _SEPARATOR_LABELS:
        if label in value and label in _TEXT:
            value = value.replace(label, _TEXT[label])
    return value


# ── Paths ─────────────────────────────────────────────────────────────────────

SCRIPT_DIR   = Path(__file__).parent
PROJECT_ROOT = SCRIPT_DIR.parent


def _get_documents_dir() -> Path:
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders"
        )
        docs = Path(winreg.QueryValueEx(key, "Personal")[0])
        winreg.CloseKey(key)
        return docs
    except Exception:
        return Path.home() / "Documents"


def _get_default_cache_dir() -> Path:
    """Resolve the app's active cache directory for standalone CLI defaults."""
    try:
        if str(PROJECT_ROOT) not in sys.path:
            sys.path.insert(0, str(PROJECT_ROOT))
        from src.utils.settings import AppSettings
        return AppSettings.get_cache_dir()
    except (ImportError, OSError) as e:
        logger.debug(f"Falling back to Documents cache default: {e}")
        return _get_documents_dir() / "Smart Citizen" / "LIVE" / "cache"


def _get_default_forge_dir() -> Path:
    """Resolve the DataForge cache directory for standalone CLI defaults.

    Mirrors AppSettings.get_dataforge_cache_dir() — AppData\\Local, not
    Documents, so the ~1.2 GB XML cache stays out of OneDrive. Named through
    get_dataforge_cache_leaf(), which creates nothing (#494): the generator
    needs a cache that is already there, and only adds its lookup pickles
    to it.
    """
    try:
        if str(PROJECT_ROOT) not in sys.path:
            sys.path.insert(0, str(PROJECT_ROOT))
        from src.utils.settings import AppSettings
        return AppSettings.get_dataforge_cache_leaf()
    except (ImportError, OSError) as e:
        logger.debug(f"Falling back to LocalAppData forge default: {e}")
        local_appdata = Path(
            os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
        )
        return local_appdata / "Smart Citizen" / "LIVE" / "cache" / "dataforge"


APP_CACHE_DIR    = _get_default_cache_dir()
DEFAULT_BASE_INI = APP_CACHE_DIR / "base.ini"
DEFAULT_FORGE_DIR = _get_default_forge_dir()

OUTPUT_DIR = APP_CACHE_DIR


# ── INI helpers ───────────────────────────────────────────────────────────────

# Deletion table for counting high (non-ASCII) bytes at C speed: translating
# with this removes every byte >= 0x80, so the length delta is the count.
_HIGH_BYTES = bytes(range(0x80, 0x100))


def _read_ini_text(path: Path) -> str:
    """Read an INI file's text, tolerating non-UTF-8 content (#251).

    Mirror of src/parser/ini_parser._read_ini_text — duplicated so this
    script stays stdlib+lxml-only for standalone runs (same shape as the
    existing parse_ini/parse_ini_file parallelism); see that copy for the
    full failure-shape rationale. In short: a strict decode crashed the
    whole enhancements run on one corrupt byte (#251). A few corrupt bytes
    in an otherwise-UTF-8 file get UTF-8 errors="replace" (a cp1252 decode
    would mojibake every legitimate multi-byte character); a genuinely
    ANSI/cp1252 file gets a cp1252 decode (a UTF-8 replace-decode would
    destroy every high byte). Discriminated by whether the UTF-8
    replacement count tracks the file's high-byte count.
    """
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    body = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
    utf8_replaced = body.decode("utf-8", errors="replace")
    bad = utf8_replaced.count("�")
    high = len(body) - len(body.translate(None, _HIGH_BYTES))
    if bad * 2 <= high:
        logger.warning(
            f"{path} is UTF-8 with {bad} corrupt byte(s) "
            f"(of {high} non-ASCII); replaced with U+FFFD"
        )
        return utf8_replaced
    logger.warning(f"{path} is not UTF-8 (looks ANSI); decoding as Windows-1252")
    return body.decode("cp1252", errors="replace")


def parse_ini(path: Path) -> dict[str, str]:
    result = {}
    # split('\n') + rstrip('\r'), NOT str.splitlines(): splitlines also
    # breaks on U+2028/U+0085 etc., which a loc value could legitimately
    # contain — file iteration never split on those and neither do we.
    for line in _read_ini_text(path).split("\n"):
        line = line.rstrip("\r")
        if not line.strip() or line.strip().startswith(";"):
            continue
        if "=" not in line:
            continue
        k, _, v = line.partition("=")
        lookup_key = k.strip().split(",")[0].strip()
        if lookup_key:
            result[lookup_key] = v.strip()
    return result


# How much of one text the game holds (#624): 16,384 bytes of UTF-8. Plain
# English, a byte a character, showed in full up to there: a 20,000-character
# contract description, set as a custom value on LIVE 4.10 (2026-11-27),
# showed in the Contracts app up to about 16,384 characters, each line break
# counted as one, and the rest was cut off with no error.
GAME_TEXT_BYTES = 16_384
# Text with three-byte characters was cut sooner, with junk letters after it:
# a test text of curly apostrophes on 5.0 (2026-12-21) stopped at about 13,600
# bytes in the Contracts app and 15,000 in the Journal. A text past this is
# named in the log (#624).
TEXT_CUT_BYTES = 15_000
# A contract text past half of what the game holds is named too (#624), so a
# game update that makes the mission texts longer is seen well before the
# game would cut one off. The longest on Star Citizen 5.0.0 is 4,898 bytes in
# English at 8 ships per type (6,395 at All), and 5,869 in Russian.
CONTRACT_TEXT_MARK = GAME_TEXT_BYTES // 2


def text_bytes(value: str) -> int:
    """The size of an INI *value* in UTF-8 bytes as the game holds it, each
    ``\\n`` escape being one line break (#624). A Chinese, Japanese or Korean
    character counts three, and markup such as ``<EM4>`` counts too."""
    return len(value.encode("utf-8")) - value.count("\\n")


def write_ini(path: Path, entries: dict[str, str], contract_texts: bool = False) -> None:
    """Write *entries* to *path* in one step, sorted by key. A text past
    TEXT_CUT_BYTES gets a WARNING naming it, and with *contract_texts* so does
    one past CONTRACT_TEXT_MARK (#624). Every text is written whole: the
    warning is only for whoever reads the log."""
    path.parent.mkdir(parents=True, exist_ok=True)
    mark = CONTRACT_TEXT_MARK if contract_texts else TEXT_CUT_BYTES
    buf = io.StringIO()
    long_texts: list[tuple[str, int]] = []
    for k, v in sorted(entries.items()):
        text = _localize_separators(v) if _TEXT else v
        buf.write(f"{k}={text}\n")
        size = text_bytes(text)
        if size > mark:
            long_texts.append((k, size))
    # In one step, so a cut-off run leaves the old INI whole. Same bytes as
    # path.write_text: UTF-8, no BOM, CRLF on Windows.
    atomic_write_text(path, buf.getvalue())
    logger.info(f"Written {len(entries):,} entries -> {path}")
    for k, size in long_texts:
        if size > TEXT_CUT_BYTES:
            logger.warning(f"{k} in {path.name} is {size:,} bytes, "
                           f"and the game can cut a text off past {TEXT_CUT_BYTES:,}")
        else:
            logger.warning(f"{k} in {path.name} is {size:,} bytes, "
                           f"over half of the {GAME_TEXT_BYTES:,} the game holds")


# ── Derived-lookup disk cache ─────────────────────────────────────────────────
# Walking the DataForge tree is expensive (scitem most of all). These
# lookups are pure functions of the DataForge cache contents, so we pickle
# them under cache/dataforge/.lookups/ keyed on the .p4k_mtime stamp written
# by pak_extractor.py. When DataForge is re-extracted, the stamp changes and
# the cache is invalidated automatically.

# Per-cache builder version. Bump the value whenever the builder for that
# cache changes its WHAT-it-collects semantics (new source dirs, schema
# additions, etc.) so existing pickled results from before the change get
# detected as stale and rebuilt — the .p4k_mtime fingerprint alone can't
# catch this because the underlying DataForge data hasn't changed, only
# our parsing of it has.
#
# History:
#   blueprint_pools v2 (1.3.1) — walks all crafting/blueprintrewards/
#     subdirs (was: only blueprintmissionpools/). Adds ~40 new pool
#     records that 4.8 PTU references via 48blueprints/ + a new
#     xenothreat2rewards/ dir.
#   blueprint_pools v3 (1.3.1) — fallback name from blueprint XML
#     filename when the entityClass UUID isn't __ref'd anywhere in
#     the cache (PTU WIP state — blueprints shipped ahead of their
#     entity records, e.g. fuel-nozzle blueprints in 4.8). Without
#     this the pool's names list ended up empty and the entire pool
#     was dropped, swallowing the [BP?] tag for those missions.
#   blueprint_pools v4 (1.3.1) — second-tier filename-stem fallback
#     (entity_names_by_filename) before falling through to the ugly
#     filename-derived placeholder. Recovers real localized names
#     ("Norfield", "Harkin", "RN-7s") for fuel-nozzle blueprints
#     whose entityClass UUIDs are CIG-WIP-broken — the entity XML
#     itself ships in entities/scitem/ with the matching stem and
#     a clean Localization Name attribute, we just couldn't reach
#     it via UUID. v3 produced "Nozzle Fuelgiver Grin Nozzlefast";
#     v4 produces "Norfield".
#   scitem_lookups v2 (1.3.1) — return tuple shape changed from
#     (mag_lookup, entity_names) to (mag_lookup, entity_names,
#     entity_names_by_filename) to feed the v4 blueprint_pools
#     filename-stem fallback. v1 pickles will fail to unpack into
#     the new 3-tuple, so we MUST invalidate them.
#   scitem_lookups v3 (1.4.0) — added a fourth tuple slot
#     (entity_name_tags: ref → "[CLASS-Sx-grade]") so blueprint pool
#     items get the same annotation components do in their stock title.
#     v2 pickles unpack as 3-tuples and would crash on the new 4-tuple
#     consumer, so bump invalidates them.
#   blueprint_pools v5 (1.4.0) — pool item names now carry the inline
#     [CLASS-Sx-grade] tag when the underlying entity is a tagged
#     component (shield/cooler/powerplant/qdrive/radar). Old v4 pickles
#     stored the un-annotated strings, so reusing them would silently
#     undo the new annotation on cache hit.
#   blueprint_pools v6 (1.4.0) — strip the leading CIG-baked size prefix
#     (``S0 ``, ``S00 ``, ``S1 ``…) from blueprint-list display names
#     so mining-head entries like "S0 Helix" render as "Helix" alongside
#     tagger-classified items, instead of carrying a second size
#     convention CIG embedded in the loc-name attribute. v5 pickles
#     hold the un-stripped names, so reusing them would defeat the strip.
#   scitem_lookups v4 / blueprint_pools v7 (1.4.0) — _component_name_tag
#     gained a fallback path that tags items lacking the full
#     Size:/Grade:/Class: trio, using Item Type: as a Class: substitute
#     and emitting partial shapes like [MIN-S0-B] (Helix) or [MIN-S0]
#     (Arbor MHV). Both lookups stored values produced by the strict-only
#     tagger and would silently keep mining heads / lasers untagged on
#     cache hit, so both invalidate together.
#   blueprint_pools v8 (1.4.0) — return tuple shape changed from
#     ``dict[uuid, items]`` to ``(dict[uuid, items], dict[uuid, name])``
#     so downstream rendering can derive rank-tier labels (Rank 0–1,
#     Rank 2–3, Rank 4) from the pool filename and emit them in the
#     POTENTIAL BLUEPRINTS sub-section headers. v7 pickles unpack as
#     a bare dict and crash the new 2-tuple consumer, so bump invalidates.
#   scitem_lookups v5 / blueprint_pools v9 (1.4.0) — ``build_scitem_lookups``
#     now honours the user's components ``TagConfig`` when rendering the
#     ``[CLASS-Sx-grade]`` entries that get baked onto mission POTENTIAL
#     BLUEPRINTS names. Pre-fix the tag was always rendered with the
#     DEFAULTS, so a user who set the Tag Builder to "Long (Military)" /
#     enclosing "Round" / etc. saw their components pipeline emit the new
#     style but mission descriptions still emitted ``[MIL-S3-B]``. The
#     cache key now folds in a hash of the components config (via
#     _cached_lookup's extra_key); both caches invalidate when the user
#     edits their config so the next run rebuilds with the new style.
#   scitem_lookups v6 / blueprint_pools v10 (2.0.0) — FPS weapons no longer
#     get a [CLASS-Sx-grade] tag: _component_name_tag was matching their
#     size/grade data by accident, surfacing nonsense tags like "[S30-A]
#     Rifle" in blueprint lists. build_scitem_lookups now skips anything
#     under fps_weapons. Separately, the CIG size-prefix strip is bounded
#     (<= _MAX_CIG_SIZE) so a real product name like "S71 Rifle" keeps its
#     "S71" instead of being mangled to "Rifle". Both lookups carry the
#     affected names, so both bump to force a rebuild.
#   scitem_lookups v7 / blueprint_pools v11 / standings v2 (2.0.0) —
#     per-language enhancement generation (#30) made the generation loc
#     language-dependent, but these caches key only on DataForge build:
#     a French-first build would bake French names/standings into the
#     pickle and the next English run would silently reuse them. The
#     builders now always consume the ENGLISH base.ini loc (annotations
#     deliberately stay English under #30 option A), making the cached
#     values language-independent again. Bump flushes any pickle built
#     from a non-English loc before this fix.
#   scitem_lookups v8 / blueprint_pools v12 (2.1.0, #160) — typeless component
#     tags ("[S1-A]" — size+grade, no class) are no longer woven into
#     blueprint lists. Armour, magazines and salvage/mining heads expose
#     Size/Grade but no ship-component class, so they were picking up a
#     meaningless "[S1-A]" in POTENTIAL BLUEPRINTS. entity_name_tags now keeps
#     only CLASS/TYPE-qualified tags; both lookups carry the affected names so
#     both bump to force a rebuild.
#   standings v3 (#239 review follow-up) — _build_standings now returns a
#     (rank_lookup, track_lookup) 2-tuple instead of a bare rank dict, folding
#     in the former standalone standing_tracks job so the standings XMLs are
#     only walked once. v2 pickles unpack as a bare dict and crash the new
#     2-tuple consumer, so bump invalidates.
#   scitem_lookups v9 (2.3.0, #266) — build_scitem_lookups now emits
#     fuel-nozzle and mining-laser entries into entity_name_tags (the new
#     bare-type tagging). A v8 pickle predates those entries (or, for
#     pre-scope-cut tester builds, carries retired [SCM] scraper tags), so
#     an unchanged-DataForge regen would weave mission bullets from stale
#     tags: mining lasers have no loc-derived name_fallback_tags rescue, so
#     without this bump their bullets silently stay untagged.
#   scitem_lookups v10 / blueprint_pools v14 (2.3.0, #345) — the size-line
#     regex now tolerates CIG's S-prefixed form ("Size: S0"), so the four
#     Mining Head lasers, bomb racks, scopes, and the NOVA gatling emit a
#     size in their tags where they previously rendered size-less (e.g.
#     "[Mining Laser]" -> "[Mining Laser-S0]"). Both caches bake rendered
#     tags into their stored names, so both bump or a regen against an
#     unchanged DataForge keeps serving the size-less text.
#   blueprint_pools v15 (3.0.0, found in the #492 review) — the loc-derived
#     name_fallback_tags (fuel nozzle [FN]) were built from the run's own
#     language, which has no English "Item Type: Fuel Nozzle" line, so a
#     translated run pickled pools with untagged nozzle bullets and the next
#     English run reused them. They now read the English loc (tag_loc); the
#     bump flushes any pickle a translated run wrote before the fix.
#   xml_path_index v2 (2.2.0, #231 follow-up) — main() now wraps forge_dir
#     (and everything derived from it, including records_dir) via
#     win_paths.win_long_path before building this index, so its stored path
#     strings carry the \\?\ long-path prefix. xml_path_index had no entry
#     here before, so it silently defaulted to "v1" forever — a pickle built
#     by a pre-#231 run (unprefixed paths, same DataForge fingerprint) was
#     reused indefinitely, mixing unprefixed indexed paths with the now-
#     prefixed bp_dir/entity_dir callers compare them against and crashing
#     scan_crafting_blueprints's xml_file.relative_to(bp_dir) with "not in
#     the subpath of". Bump flushes any pre-#231 pickle.
#   scitem_lookups v11 / blueprint_pools v16 (#522) — both pickles
#     now hold only XML facts, keyed on the DataForge build alone: no loc
#     text, no Tag Builder config, no annotate toggle and no English-loc
#     fallback mark (the extra_key is gone). The names and the
#     [CLASS-Sx-grade] tags are rendered from those facts on every run
#     (_render_scitem_lookups, and the name loop in
#     build_blueprint_pool_lookup), so a Tag Builder change no longer
#     re-parses the ~24k scitem XMLs and the pool/blueprint XMLs, and a run
#     that fell back to its own language has nothing in them to leave for
#     the next English run. The value shapes changed, so both bump.
#   reputation v2: reads the faction and guild reward folders too
#     (REPUTATION_REWARD_FOLDERS). A v1 pickle of the same DataForge build
#     lacks them, and the missions that use them would keep showing no Rep.
_LOOKUP_VERSIONS: dict[str, str] = {
    # v13: tags apply regardless of name-resolution tier + loc-derived
    # name_fallback_tags for bare-type items (fuel nozzle [FN] missing
    # from mission text) + #281 filename-fallback aliases. Without this
    # bump, a regen against an unchanged DataForge reuses pools baked
    # before those fixes and the mission text stays untagged/garbled.
    # v15: name_fallback_tags read the English loc (see the history above).
    # v16: XML facts only (#522, see the history above).
    "blueprint_pools": "v16",
    "scitem_lookups": "v11",
    # Each ship entity's own tags, name loc key and file stem
    # (build_ship_spawn_facts). v2: the stem, for the model fallback. v3: the
    # bounding-box size, for the Simple summary's order.
    "ship_spawn_tags": "v3",
    # Each mission location template's tags and strings
    # (build_location_region_facts), for the Regions block.
    "location_regions": "v1",
    "reputation": "v2",
    "standings": "v3",
    "wearables": "v1",
    "xml_path_index": "v2",
}


def _dataforge_cache_key(forge_dir: Path) -> str:
    """Return a stable fingerprint for the current DataForge cache.

    Uses the .p4k_mtime stamp file written by pak_extractor. Falls back to
    the records directory mtime so the cache is still key-able if the stamp
    is missing (e.g. manually extracted dataforge).
    """
    stamp = forge_dir / ".p4k_mtime"
    if stamp.exists():
        try:
            return stamp.read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            # ValueError: a corrupt stamp raises UnicodeDecodeError (#251
            # bug class) — fall through to the records-dir heuristic.
            pass
    records = forge_dir / DATAFORGE_RECORDS_SUBPATH
    if records.exists():
        return f"mtime:{int(records.stat().st_mtime)}"
    return "unknown"


def _cached_lookup(forge_dir: Path, name: str, builder, extra_key: str = ""):
    """Memoize *builder*'s output to cache/dataforge/.lookups/{name}.pkl.

    Cache key is ``{builder_version}:{dataforge_fingerprint}[:extra_key]``.
    Any of the three changing invalidates the cache: re-extracting Data.p4k
    changes the fingerprint; updating the builder's collection logic bumps
    the version in _LOOKUP_VERSIONS; passing a different *extra_key* (used
    by standings for the English-loc fallback mark and by xml_path_index for
    the folder it lists; scitem_lookups and blueprint_pools used it for the
    components Tag Builder config until they came to hold XML facts only,
    #522) bumps the third segment. An unreadable pickle (a truncated one from a
    run cut off before these writes became atomic, say) is rebuilt, with an
    INFO line, since a rebuild re-reads its whole subtree. The pickle is
    written in one step, so a run cut off mid-write keeps the old one.
    """
    cache_dir = forge_dir / DATAFORGE_LOOKUPS_SUBPATH
    cache_file = cache_dir / f"{name}.pkl"
    builder_version = _LOOKUP_VERSIONS.get(name, "v1")
    key = f"{builder_version}:{_dataforge_cache_key(forge_dir)}"
    if extra_key:
        key = f"{key}:{extra_key}"

    if cache_file.exists():
        try:
            with cache_file.open("rb") as f:
                stored_key, value = pickle.load(f)
            if stored_key == key:
                logger.info(f"Lookup cache hit: {name} ({builder_version})")
                return value
            else:
                logger.info(
                    f"Lookup cache invalidated: {name} "
                    f"(stored={stored_key!r}, expected={key!r})"
                )
        except (pickle.PickleError, OSError, EOFError, ValueError) as e:
            logger.info(f"Lookup cache unreadable, rebuilding: {name} ({type(e).__name__})")

    value = builder()
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        with atomic_writer(cache_file, "wb") as f:
            pickle.dump((key, value), f, protocol=pickle.HIGHEST_PROTOCOL)
    except (pickle.PickleError, OSError) as e:
        logger.debug(f"Could not write lookup cache {name}: {e}")
    return value


def _build_xml_path_index(records_dir: Path) -> dict[str, list[str]]:
    """Single-pass walk of records_dir → {rel_posix_subdir: [sorted_abs_path_str, ...]}.

    Built once per DataForge cache version and pickled via _cached_lookup so
    the OS directory walk only happens on a cold cache. Callers use
    _index_rglob() to get the file list for a given directory subtree.

    The walk stays rglob's, so the folders keep rglob's order, which every
    reader's file order follows. Only the relative folder key is worked out
    once per folder (keyed on the path text up to the last separator) rather
    than with Path.relative_to for each of the ~31k files (#522).
    """
    idx: dict[str, list[str]] = defaultdict(list)  # type: ignore[assignment]
    key_by_folder: dict[str, str] = {}
    for xml_file in records_dir.rglob("*.xml"):
        path_str = str(xml_file)
        folder = path_str[:path_str.rfind(os.sep)]
        key = key_by_folder.get(folder)
        if key is None:
            key = xml_file.parent.relative_to(records_dir).as_posix()
            key_by_folder[folder] = key
        idx[key].append(path_str)
    return {k: sorted(v) for k, v in idx.items()}


def _index_rglob(xml_path_index: dict, entity_dir: Path, records_dir: Path) -> list[Path]:
    """Return all XML paths under entity_dir using the pre-built index.

    Equivalent to list(entity_dir.rglob("*.xml")) but O(#dirs) instead of
    O(#files) when the index is already in memory.
    """
    prefix = entity_dir.relative_to(records_dir).as_posix()
    result: list[Path] = []
    for key, paths in xml_path_index.items():
        if key == prefix or key.startswith(prefix + "/"):
            result.extend(Path(p) for p in paths)
    return result


def _indexed_xml_files(
    entity_dir: Path,
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
):
    """Every XML file under entity_dir, index-aware when available.

    Extracted (#413 review follow-up) after the third identical copy of this
    ternary showed up across the file's three contractgen-XML walkers
    (scan_contract_generators, the Battaglia RS-tag scan, and the
    calculated-reward scan) -- root CLAUDE.md's DRY calibration
    treats a third repeat as the extraction signal. Named for any folder
    since the #492 wearables scan uses it too. _index_rglob's other ~10
    callers (templates/bp/scitem/ammo/pu_missions dirs, etc.) still spell
    the ternary out: folding them in would be a much larger, unrelated
    refactor.
    """
    return (
        _index_rglob(xml_path_index, entity_dir, records_dir)
        if xml_path_index is not None and records_dir is not None
        else entity_dir.rglob("*.xml")
    )


def _item_files(
    folder: Path,
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
    forge_dir: Path | None = None,
    patched: "frozenset[str] | None" = None,
):
    """``(path, XML)`` for every item under *folder*, a folder of items (#663).

    With the item database an extraction saved in *forge_dir* (dcb_items) an
    item comes from there, cut down to the values the walks take: most have
    no file in such a cache. It is what the game shipped, so the items that
    DataForge patches change, *patched*, are read from their files, and
    without *patched* every item that has one. Without the database every
    item has a file and is read from it.
    """
    files = _indexed_xml_files(folder, xml_path_index, records_dir)
    items = None if forge_dir is None else load_items(forge_dir / DATAFORGE_ITEMS_FILE)
    if items is None:
        for xml_file in open_ahead(files):
            yield xml_file, xml_file.read_bytes()
        return
    inside = f"{folder.relative_to(records_dir).as_posix()}/"
    if patched is None:
        whole = {f.relative_to(records_dir).as_posix().lower(): f for f in files}
    else:
        whole = {rel: records_dir / rel for rel in patched
                 if rel.startswith(inside) and (records_dir / rel).is_file()}
    paths = sorted({rel for rel in items if rel.startswith(inside)} | whole.keys())
    whole_files = iter(open_ahead([whole[rel] for rel in paths if rel in whole]))
    for rel in paths:
        if rel in whole:
            xml_file = next(whole_files)
            yield xml_file, xml_file.read_bytes()
        else:
            yield records_dir / rel, items[rel].encode("utf-8")


def _parse_xml_file(xml_file: Path) -> ET.Element:
    """The root element of *xml_file*, as ``ET.parse(xml_file).getroot()``
    gives it: the same default parser, so the same tree, and the same
    ParseError for a file lxml cannot parse. Reading the bytes in one call
    and handing them to lxml is faster on Windows than letting lxml read the
    file itself: on a LIVE cache the ~2.6k pu_missions XMLs parse in 0.53 s
    instead of 0.73 s, the ~8.5k ships scitem XMLs in 2.1 s instead of
    2.8 s (#522)."""
    return ET.fromstring(xml_file.read_bytes())


def _parse_xml_roots(xml_files):
    """Yield each file's parsed root in order, one at a time, skipping a
    file lxml cannot parse: scan_contract_generators' own walk when it is
    not handed the roots, which only its direct callers in the tests do (a
    generation hands them over from _contractgen_roots)."""
    for xml_file in xml_files:
        try:
            root = _parse_xml_file(xml_file)
        except ET.ParseError:
            continue
        yield root


ENHANCEMENT_SEPARATOR = "\\n\\n--- STATS ---\\n"
# Medical consumables (CureLife pens) have no numeric stats — just a plain
# effect summary — so they get their own header instead of "--- STATS ---".
EFFECT_SEPARATOR = "\\n\\n--- EFFECT ---\\n"
MISSION_SEPARATOR = "\\n\\n<EM3>MISSION DETAILS</EM3>\\n"
# #153: when the user opts to show stats ABOVE the prose description, the stats
# block leads and a plain divider separates it from the (less-important) PR
# blurb — no "--- STATS ---" label needed since the stats are right at the top.
STATS_PREPEND_SEPARATOR = "\\n\\n------\\n\\n"

# Default section header text — mirrored from AppSettings.MISSION_HEADER_DEFAULTS
# (not imported because this script runs standalone too). Keep these two
# locations in sync; the test_mission_headers regression guards either side.
_DEFAULT_MISSION_HEADERS = {
    "details":        "MISSION DETAILS",
    "blueprints":     "POTENTIAL BLUEPRINTS",
    "items":          "ITEM REWARDS",
    "blueprint_data": "BLUEPRINT DATA",
}
_DEFAULT_REP_XP_LABEL = "Rep"
_DEFAULT_MISSION_HEADER_EM_TAG = "EM3"


def _humanize_key(key: str) -> str:
    """Best-effort fallback display for a loc key with no human title:
    `Eckhart_Nyx_DefendShip` -> `Eckhart Nyx DefendShip`."""
    return key.replace("_", " ").strip()


def append_enhancements(existing_value: str, enhancements_block: str,
                        separator: str = ENHANCEMENT_SEPARATOR,
                        prepend: bool = False) -> str:
    if existing_value is None:
        existing_value = ""
    if not enhancements_block:
        return existing_value
    # Strip any existing stats/mission details block. BP/ITEMS/BLUEPRINT DATA
    # markers are intentionally NOT listed here — they're sibling sections to
    # MISSION DETAILS and belong with the base content, not treated as stale
    # augmentation. Stripping them would remove content the caller just
    # prepended in the same run (see mission desc construction in main()).
    for marker in ("\\n\\n--- STATS ---", "\\n\\n<EM3>STATS</EM3>",
                    "\\n\\n<EM3>MISSION DETAILS</EM3>",
                    "\\n\\n<EM3>== Stats ==</EM3>", "\\n\\n<EM3>== Mission Details ==</EM3>",
                    "\\n\\n== Stats ==", "\\n\\n== Mission Details =="):
        if marker in existing_value:
            existing_value = existing_value[:existing_value.index(marker)]
            break
    # #153: stats above the prose blurb when the user prefers it (stats are the
    # useful part for module-picking in the Hologlass). The "--- STATS ---"
    # header (carried in `separator`) is dropped in this mode since the block
    # leads; a plain divider sits between it and the prose.
    if prepend:
        return enhancements_block + STATS_PREPEND_SEPARATOR + existing_value
    return existing_value + separator + enhancements_block


# ── Stat formatters ───────────────────────────────────────────────────────────

_OVERHEAT_PLACEHOLDER = 450_000  # Items with this overheat temp have no real overheat stat


def _fmt(value, unit="", decimals=0) -> str:
    if value is None:
        return "?"
    try:
        v = float(value)
        if decimals:
            return f"{v:,.{decimals}f}{unit}"
        return f"{int(round(v)):,}{unit}"
    except (TypeError, ValueError):
        return str(value)


# ── XML parsing helpers ───────────────────────────────────────────────────────

def _find(root: ET.Element, tag: str) -> ET.Element | None:
    """Find first element with the given tag anywhere in the tree."""
    return root.find(f".//{tag}")


def _find_by_type(root: ET.Element, type_name: str) -> ET.Element | None:
    """Find first element matching *type_name* by either ``__type`` attribute
    (old DataForge format) or element tag (newer unforge builds emit the type
    as the tag itself and drop ``__type``)."""
    for el in root.iter():
        if el.get("__type") == type_name or el.tag == type_name:
            return el
    return None


def _attr(root: ET.Element, tag: str, attr: str, default=None):
    el = _find(root, tag)
    return el.get(attr, default) if el is not None else default


# CIG system-sentinel loc keys. When a ContractStringParam or entity
# Localization reference points at one of these, the game resolves it at
# runtime to a literal placeholder string (``<= UNINITIALIZED =>`` etc.)
# that surfaces anywhere a reference fails to bind — objective panels,
# inner-thoughts, tooltips. Augmenting these keys turns every such
# placeholder surface into a POTENTIAL BLUEPRINTS / ITEM REWARDS block,
# which is the bug we guard against in scan_contract_generators and
# _loc_key. Keep this list synced with the ``LOC_*`` entries at the top
# of base.ini.
_SENTINEL_LOC_KEYS = frozenset({
    "LOC_BADSTRING",
    "LOC_BADTOKEN",
    "LOC_DEBUG",
    "LOC_EMPTY",
    "LOC_INVALID",
    "LOC_NOINNERTHOUGHT",
    "LOC_PLACEHOLDER",
    "LOC_UNINITIALIZED",
})


def _is_sentinel_loc_ref(ref: str) -> bool:
    """Return True if *ref* (e.g. ``@LOC_UNINITIALIZED``) is a CIG sentinel.

    Accepts the raw ``@Name`` form that ContractStringParam / Localization
    attributes carry. Stripping the leading ``@`` before lookup keeps the
    check identical to the contract-generator path's set check.
    """
    if not ref:
        return True
    return ref.lstrip("@") in _SENTINEL_LOC_KEYS


# Resolved-text counterparts of the sentinel loc-keys above. When a
# `@LOC_PLACEHOLDER` reference makes it past _is_sentinel_loc_ref (e.g. via
# an attribute that doesn't go through that gate) and gets resolved by
# `loc.get`, we still want to drop the resulting `<= PLACEHOLDER =>`
# string before it appears in a stats list.
_PLACEHOLDER_TEXTS = frozenset({
    "<= PLACEHOLDER =>",
    "<= UNINITIALIZED =>",
    "<= BADSTRING =>",
    "<= BADTOKEN =>",
    "<= DEBUG =>",
    "<= EMPTY =>",
    "<= INVALID =>",
    "<= NOINNERTHOUGHT =>",
})


def _is_placeholder_text(s: str) -> bool:
    return s.strip() in _PLACEHOLDER_TEXTS


def _loc_key(root: ET.Element) -> str | None:
    """Extract the item_Desc* localization key from the entity XML."""
    for el in root.iter("Localization"):
        desc = el.get("Description", "")
        if desc.startswith("@") and not _is_sentinel_loc_ref(desc):
            return desc.lstrip("@")
    return None


def _loc_name_key(root: ET.Element) -> str | None:
    """Extract the item_Name* localization key from the entity XML."""
    for el in root.iter("Localization"):
        name = el.get("Name", "")
        if name.startswith("@") and not _is_sentinel_loc_ref(name):
            return name.lstrip("@")
    return None


def _synthesize_description(root: ET.Element, xml_file: Path, key: str) -> str:
    """Build a synthetic description from XML attributes when base.ini has no entry.

    Returns the richest available description so discovered items still appear
    in the table with useful context. Its lines are joined with the literal
    "\\n" every loc string uses: a real line break ends the entry in the INI,
    which lost everything after the first line.
    """
    parts: list[str] = []

    # 1. Item name: prefer the XML Name loc ref, fall back to filename
    name = _loc_name_key(root)
    if name:
        parts.append(name)
    else:
        stem = _humanize_key(xml_file.stem)
        if stem:
            parts.append(stem)

    # 2. Ship-specific attributes from VehicleComponentParams
    vpc = _find(root, "VehicleComponentParams")
    if vpc is not None:
        attrs: list[str] = []
        career = vpc.get("vehicleCareer", "")
        if career.startswith("@"):
            attrs.append(f"{_t('Class')}: {career.lstrip('@')}")
        role = vpc.get("vehicleRole", "")
        if role.startswith("@"):
            attrs.append(f"{_t('Role')}: {role.lstrip('@')}")
        crew = vpc.get("crewSize", "")
        if crew:
            attrs.append(f"{_t('Crew')}: {crew}")
        bbox = _find(root, "maxBoundingBoxSize")
        if bbox is not None:
            length = bbox.get("y", "")
            if length:
                attrs.append(f"{_t('Length')}: {length}m")
        if attrs:
            parts.append(" | ".join(attrs))

    # 3. Component attributes (ItemComponentParams)
    icp = _find(root, "ItemComponentParams")
    if icp is not None:
        item_type = icp.get("itemType", "")
        if item_type:
            parts.append(f"{_t('Item Type')}: {item_type}")

    # 4. Missile tracking signal type
    tp = _find(root, "targetingParams")
    if tp is not None:
        sig = tp.get("trackingSignalType", "")
        if sig:
            parts.append(f"{_t('Tracking')}: {sig}")

    return "\\n".join(parts) if parts else key.replace("_", " ")


# ── Tag emitters ─────────────────────────────────────────────────────────────
# Each emitter pulls structured data off the description text and/or XML and
# hands it to render_tag(). Format strings, ordering, separators, and the
# class/ordinance/damage label mapping all come from the TagConfig passed
# in — the function only knows how to extract the *values*, not how to lay
# them out. Default behavior (when no config is passed) matches the
# pre-refactor hardcoded output byte-for-byte; locked by
# tests/test_tag_builder.py::TestDefaultBackwardsCompat.

# CIG's internal trackingSignalType values → mapping-key form used by the
# missile TagConfig.class_mapping dict.
_MISSILE_TRACKING_RAW = ("CrossSection", "Electromagnetic", "Infrared")

# The value of a description's "Item Type: X" line. The character class
# excludes backslash so the capture stops at CIG's literal "\n" line
# separator (two characters in the parsed loc-value, not a real newline);
# the alternation covers both the literal and the real-newline form for
# robustness. Shared by the component tagger's Class: fallback, the
# bare-type tags (#266) and the armor weight tags (#492).
_ITEM_TYPE_LINE_RE = re.compile(r"Item Type:\s*([^\\\n]+?)\s*(?:\\n|\n|$)")

# Item Type → abbreviation, used as a Class: fallback when the description
# omits the Class: line. CIG authors ship components with the full
# Size:/Grade:/Class: trio but leaner items (mining heads, ship weapons,
# salvage heads) get only Size: + optional Grade: + an Item Type: line.
# Using Item Type for the abbreviation keeps those entries from falling
# through bare when they appear in blueprint lists.
#
# Ship-weapon Item Types are mapped to the same single-letter damage codes
# the strings-tab tagger (_ship_weapon_name_tag_factory) emits — "E" for
# energy (laser / plasma / neutron / tachyon), "B" for ballistic + railgun,
# "D" for distortion, "EMP" for EMP generators. That keeps the BP-list
# annotation visually consistent with the strings tab: a Tarantula GT-870
# shows as ``[B-S2] Tarantula …`` in both places. (Lookup is by ``Item
# Type:`` string after ``.strip()``, so trailing-space CIG variants like
# "Laser Cannon " match without needing duplicate keys.)
_ITEM_TYPE_ABBREV = {
    # Mining (already shipping pre-1.4.1)
    "Mining Laser":             "MIN",

    # Salvage / repair
    "Salvage Head":             "SAL",

    # Ship components
    "Shield Generator":         "SHLD",
    "Cooler":                   "COOL",
    "Power Plant":              "POWR",
    "Quantum Drive":            "QDRV",
    "Radar":                    "RADR",
    "Bomb Rack":                "BRK",

    # Ship weapons — energy damage
    "Laser Beam":               "E",
    "Laser Cannon":             "E",
    "Laser Gatling":            "E",
    "Laser Mine":               "E",
    "Laser Repeater":           "E",
    "Laser Scattergun":         "E",
    "Laser Turret":             "E",
    "Neutron Cannon":           "E",
    "Neutron Repeater":         "E",
    "Plasma Cannon":            "E",
    "Plasma Canon":             "E",  # CIG typo
    "Plasma Scattergun":        "E",
    "Tachyon Cannon":           "E",

    # Ship weapons — ballistic damage
    "Ballistic Cannon":         "B",
    "Ballistic Cannon Turret":  "B",
    "Ballistic Gatling":        "B",
    "Ballistic Gatling (x2)":   "B",
    "Ballistic Gatling Gun":    "B",
    "Ballistic Gatling Turret": "B",
    "Ballistic Repeater":       "B",
    "Ballistic Scattergun":     "B",
    "Mass Driver Cannon":       "B",
    "Railgun":                  "B",

    # Ship weapons — distortion damage
    "Distortion Cannon":        "D",
    "Distortion Repeater":      "D",
    "Distortion Scattergun":    "D",

    # Ship weapons — EMP / utility
    "EMP Generator":            "EMP",
}


# The "Size:" line in an item's description text. The leading 'S' is
# optional because CIG writes the size two ways: the bare digit most ship
# components use ("Size: 1") and an S-prefixed form on a handful of items
# ("Size: S0" on the four Mining Head lasers, "Size: S3"/"S5"/"S10" on bomb
# racks, scopes, and the NOVA gatling). The capture is the digits only, so
# both forms normalise to f"S{captured}".
#
# Shared by every tagger that reads a size off description text. It was a
# per-call-site literal until #345: _component_name_tag had been taught the
# optional 'S' but the missile, mining-laser, and ship-weapon taggers each
# kept their own bare-digit copy, so the S-prefixed items silently lost
# their size and rendered as "[Mining Laser]" instead of "[Mining Laser-S0]".
_SIZE_LINE_RE = re.compile(r"Size:\s*S?(\d+)")


def _component_name_tag(desc_value: str, root: ET.Element | None = None,
                        config: "TagConfig | None" = None,
                        component_type: str = "") -> str | None:
    """Build a bracket annotation tag from a component-style description.

    Two paths, both producing the same ``[…]`` shape:

      Strict — Size: N + Grade: A-D + Class: <recognised> → e.g. "[MIL-S1-A]"
        Ship components (shield, cooler, powerplant, qdrive, radar) all
        author this trio. Routed through ``render_tag`` so the user's
        component TagConfig (mapping / separator / enclosing / element
        ordering) is honoured. A defensive non-render_tag path preserves
        the legacy ``[CLASS-Sx-grade]`` output bit-for-bit when
        ``tag_builder`` isn't importable.

      Fallback — Size: present + at least one of {recognised Item Type,
      Grade A-D}. Class: is optional and the size may be written either
      as bare "N" or as the mining-style "SN" (S0, S00). Output shape:
        [TYPE-Sx-grade]  (e.g. "[MIN-S0-B]" — Helix, Hofstede)
        [TYPE-Sx]        (e.g. "[MIN-S0]"   — Arbor MHV with no Grade)
        [Sx-grade]       (Grade present but Item Type not in the abbreviation map)
      The fallback path skips ``render_tag`` — these items aren't the
      user-customisable ship-component case Tag Builder targets, and the
      partial output shapes don't align with the element-ordered render
      pipeline.

    Requiring at least one of {type_abbrev, grade_m} on the fallback path
    keeps a bare ``[Sx]`` from leaking onto anything that happens to have
    a Size: line (consumables, ammo containers, etc.) — the tag has to
    convey something beyond the size that's usually implied by the
    entity's own name anyway.

    Returns ``None`` when Size: itself is missing OR when the fallback's
    minimum-information bar isn't met. Those items pass through bare.

    The XML half is read by :func:`_component_tag_facts`, so the scitem
    lookup can cache those facts once per DataForge build and render the
    tags from them with :func:`_component_name_tag_from_facts`, the one
    implementation both paths share (#522).
    """
    return _component_name_tag_from_facts(
        desc_value, _component_tag_facts(root), config=config, component_type=component_type
    )


# What _component_name_tag reads from an entity root when the description
# alone does not settle the tag: (root class name, item_Name loc key,
# AttachDef Size, AttachDef Grade, AttachDef SubType, ItemComponentParams
# itemType). A plain tuple so the scitem lookup pickle holds only builtins.
# The AttachDef values are "" when there is no AttachDef, which every reader
# treats the same as an empty attribute; itemType is None without an
# ItemComponentParams.
_NO_COMPONENT_TAG_FACTS = (None, None, "", "", "", None)


def _component_tag_facts(root: ET.Element | None) -> tuple:
    """Read the XML facts :func:`_component_name_tag_from_facts` uses."""
    if root is None:
        return _NO_COMPONENT_TAG_FACTS
    attach_def = None
    attach_el = _find(root, "SAttachableComponentParams")
    if attach_el is not None:
        attach_def = attach_el.find("AttachDef")
    if attach_def is not None:
        attach = (attach_def.get("Size", ""), attach_def.get("Grade", ""),
                  attach_def.get("SubType", ""))
    else:
        attach = ("", "", "")
    root_tag = root.tag.split(".")[-1] if "." in root.tag else root.tag
    icp = _find(root, "ItemComponentParams")
    item_type = icp.get("itemType", "") if icp is not None else None
    return (root_tag, _loc_name_key(root)) + attach + (item_type,)


def _component_name_tag_from_facts(desc_value: str, facts: tuple,
                                   config: "TagConfig | None" = None,
                                   component_type: str = "") -> str | None:
    """:func:`_component_name_tag` on the facts :func:`_component_tag_facts`
    read from the entity root (``_NO_COMPONENT_TAG_FACTS`` for no root)."""
    root_tag, name_key, attach_size, attach_grade, attach_subtype, item_type = facts
    attach_grade_letter = None
    attach_class_name = None

    # _SIZE_LINE_RE tolerates the optional leading 'S' (see its definition).
    # Fallback chain when the loc text doesn't match (translated base.ini,
    # e.g. French "Taille : 3" — #30): entity class name (_S03_ → S3), then
    # the loc-name key's size token, then the AttachDef Size attribute.
    # The loc-key fallback outranks AttachDef because several entities can
    # share one loc key (the Spirit A1 and Starlancer racks both point at
    # item_NameMRCK_S03_…) while authoring different AttachDef sizes —
    # like the desc text, the key token is the same whichever entity is
    # scanned last, so the emitted tag stays deterministic and matches the
    # English output.
    size_m = _SIZE_LINE_RE.search(desc_value)
    size = size_m.group(1) if size_m else None
    if size is None and root_tag is not None:
        xml_size = _extract_item_size(root_tag)
        if xml_size:
            size = xml_size.lstrip("S")
    if size is None and name_key:
        key_size = _extract_item_size(name_key)
        if key_size:
            size = key_size.lstrip("S")
    if size is None and attach_size.isdigit():
        size = attach_size
    if size is None:
        return None

    grade_m = re.search(r"Grade:\s*([A-D])", desc_value)
    class_m = re.search(r"Class:\s*(\w+)", desc_value)

    if not grade_m and attach_grade.isdigit():
        g_idx = int(attach_grade) - 1
        if 0 <= g_idx <= 3:
            attach_grade_letter = "ABCD"[g_idx]

    if not class_m and attach_subtype:
        # CamelCase → space-separated (e.g. "BombRack" → "Bomb Rack")
        attach_class_name = re.sub(r"([a-z])([A-Z])", r"\1 \2", attach_subtype)

    # Resolve effective grade and class for downstream paths
    grade_letter = (grade_m.group(1) if grade_m else None) or attach_grade_letter
    class_name = (class_m.group(1) if class_m else None) or attach_class_name

    # When Class: is missing from text, try to derive from XML ItemComponentParams
    xml_item_type = None
    if not class_name and item_type is not None:
        # CamelCase → space-separated, same split as attach_class_name
        # (e.g. "ShieldGenerator" → "Shield Generator")
        xml_item_type = re.sub(r"([a-z])([A-Z])", r"\1 \2", item_type)

    # Strict path: full ship-component trio with a recognised class →
    # render via the Tag Builder pipeline so user customisation applies.
    if grade_letter and class_name and class_name in DEFAULT_COMPONENT_CLASS_MAPPING:
        cfg = config or DEFAULT_TAG_CONFIGS.get("components")
        if cfg is not None and render_tag is not None:
            values = {
                "class": class_name,
                "size":  size,
                "grade": grade_letter,
            }
            if component_type:
                values["type"] = component_type
            out = render_tag(cfg, values)
            if out:
                return out
        # Defensive fallback when tag_builder isn't importable (e.g. tests
        # in environments without src/ on the path). Preserves the legacy
        # hardcoded output shape.
        abbrev_tuple = DEFAULT_COMPONENT_CLASS_MAPPING.get(class_name)
        if abbrev_tuple:
            return f"[{abbrev_tuple[1]}-S{size}-{grade_letter}]"

    # Fallback path: classify by Item Type when Class: is missing or
    # unrecognised.
    type_abbrev = None
    type_m = _ITEM_TYPE_LINE_RE.search(desc_value)
    if type_m:
        type_abbrev = _ITEM_TYPE_ABBREV.get(type_m.group(1).strip())
    # Fall back to XML-derived item type when text has no Item Type: line
    if not type_abbrev and xml_item_type:
        type_abbrev = _ITEM_TYPE_ABBREV.get(xml_item_type)
    # Fall back to AttachDef SubType (bomb racks, etc.)
    if not type_abbrev and class_name:
        type_abbrev = _ITEM_TYPE_ABBREV.get(class_name)

    if not type_abbrev:
        return None

    parts: list[str] = [type_abbrev, f"S{size}"]
    if grade_letter:
        parts.append(grade_letter)
    return f"[{'-'.join(parts)}]"


def _missile_name_tag(desc_value: str, root: ET.Element | None = None,
                      config: "TagConfig | None" = None) -> str | None:
    """Render the missile/torpedo/bomb tag.

    Prefers the XML's ``trackingSignalType`` attribute (on
    ``<targetingParams>``) over the loc-text "Tracking Signal: …" line so we
    stay correct even if a description is edited or translated. Size gets the
    same treatment: the loc-text "Size: N" line is tried first, with the
    ``AttachDef Size`` attribute as the XML fallback — without it, translated
    base.ini files (e.g. French "Taille : 3") produced no missile name tags
    at all (#30). Bombs (no guidance) yield an empty ordinance value —
    render_tag's empty-drop then falls through to the size element alone
    (e.g. ``[S2]``).
    """
    size_m = _SIZE_LINE_RE.search(desc_value)
    size = size_m.group(1) if size_m else None

    seeker_raw = None
    is_bomb = False
    if root is not None:
        for el in root.iter():
            # Bombs are unguided ordinance — they carry no trackingSignalType
            # but author `AttachDef Type="Bomb"` (and an SCItemBombParams
            # element) instead. Catch them on the same single-pass iter so
            # the ordinance element resolves to "Bomb" → "B" through
            # DEFAULT_MISSILE_ORDINANCE_MAPPING and the rendered tag is
            # [B-S3] rather than the pre-fix bare-size [S3].
            if el.tag.endswith("AttachDef"):
                if size is None:
                    raw_size = el.get("Size", "")
                    if raw_size.isdigit():
                        size = raw_size
                if not is_bomb and el.get("Type") == "Bomb":
                    is_bomb = True
            if not is_bomb and (el.tag.endswith("SCItemBombParams")
                                or el.tag == "SCItemBombParams"):
                is_bomb = True
            if seeker_raw is None and (el.tag.endswith("targetingParams")
                                       or el.tag.endswith("TargetingParams")):
                raw = el.get("trackingSignalType")
                if raw in _MISSILE_TRACKING_RAW:
                    seeker_raw = raw
            if is_bomb and seeker_raw is not None and size is not None:
                break
    if size is None:
        return None
    if seeker_raw is None and not is_bomb:
        m = re.search(r"Tracking Signal:\s*([A-Za-z ]+?)(?:\\n|\n|$)", desc_value)
        if m:
            normalized = m.group(1).replace(" ", "")
            for raw in _MISSILE_TRACKING_RAW:
                if normalized.lower() == raw.lower():
                    seeker_raw = raw
                    break

    cfg = config or DEFAULT_TAG_CONFIGS.get("missiles")
    if cfg is None or render_tag is None:
        return None
    # Feed raw values; render_tag's empty-value drop handles both branches.
    # Guided missiles (seeker_raw set) keep size enabled by default →
    # [IRS2]; bombs resolve to "Bomb" → [B-S3] via the mapping; anything
    # else with neither marker collapses ordinance → [S2]. The [IRS2]
    # default is a deliberate change from the pre-refactor [IR] output —
    # issue thread feedback asked for size to be visible on guided
    # missiles ("might have multiple IR missiles and have to wait for the
    # name to scroll to identify what size it is"). Users who prefer the
    # old behavior can disable Size in the Tag Builder UI.
    ordinance = "Bomb" if is_bomb else (seeker_raw or "")
    out = render_tag(cfg, {"ordinance": ordinance, "size": size})
    return out or None


def _build_mining_laser_tag_cfg(mining_cfg_src: "TagConfig | None") -> "TagConfig | None":
    """Build the Type(+Size) TagConfig used to tag ship-mounted mining
    lasers, gated by the same Components > Type toggle as every other
    DEFAULT_COMPONENT_TYPE_MAPPING entry -- opt-in, not force-shown
    (#266). Size rides along too only if the user's Components > Size
    element is also enabled (true by default). None when Type is
    disabled or no builder config is available.

    Shared by _ship_weapon_name_tag_factory (tags the mining laser's own
    item_Name) and build_scitem_lookups (tags its mission-blueprint
    bullet), so the two Type+Size tagging paths can't drift out of sync.
    """
    if mining_cfg_src is None or ElementSpec is None:
        return None
    type_el = _component_element(mining_cfg_src, "type")
    if type_el is None or not type_el.enabled:
        return None
    elements = [ElementSpec(kind="type", enabled=True, style=type_el.style or "med")]
    size_el = _component_element(mining_cfg_src, "size")
    if size_el is not None and size_el.enabled:
        elements.append(ElementSpec(kind="size", enabled=True, style=size_el.style or "sn"))
    return TagConfig(
        elements=elements,
        separator=mining_cfg_src.separator,
        enclosing=mining_cfg_src.enclosing,
        placement=mining_cfg_src.placement,
        class_mapping=mining_cfg_src.class_mapping,
    )


def _mining_laser_component_tag(desc_value: str, root: "ET.Element | None",
                                 mining_tag_cfg: "TagConfig | None") -> str | None:
    """Render the component-style Type(+Size) tag for a ship-mounted
    mining laser entity (e.g. ``[Mining Laser-S1]``), or None when the
    entity isn't a mining laser, no tag config is available, or
    render_tag can't be imported.

    Size prefers the entity class name attribute (matches
    _extract_item_size elsewhere), falling back to a Size: N line in the
    description. Shared by _ship_weapon_name_tag_factory and
    build_scitem_lookups -- see _build_mining_laser_tag_cfg.
    """
    if mining_tag_cfg is None or render_tag is None or root is None:
        return None
    if _find(root, "SEntityComponentMiningLaserParams") is None:
        return None
    return _mining_laser_tag_from_name(desc_value, _mining_laser_name_attr(root), mining_tag_cfg)


def _mining_laser_name_attr(root: ET.Element) -> str:
    """The entity class name a mining laser's tag reads its size from."""
    return root.get("Name") or root.get("name") or ""


def _mining_laser_tag_from_name(desc_value: str, name_attr: str,
                                mining_tag_cfg: "TagConfig | None") -> str | None:
    """:func:`_mining_laser_component_tag` for a known mining laser, from
    its entity class name, so the scitem lookup can render the tag from
    cached facts with the same code (#522)."""
    if mining_tag_cfg is None or render_tag is None:
        return None
    size = None
    m = re.search(r"_S0*(\d+)_", name_attr)
    if m:
        size = str(int(m.group(1)))
    if not size:
        ds = _SIZE_LINE_RE.search(desc_value)
        if ds:
            size = ds.group(1)
    out = render_tag(mining_tag_cfg, {"type": "Mining Laser", "size": size or ""})
    return out or None


def _ship_weapon_name_tag_factory(ammo_lookup: dict, config: "TagConfig | None" = None,
                                   mining_laser_config: "TagConfig | None" = None):
    """Build a closure-tagger for ship weapons.

    Needs the ammo_lookup to resolve the dominant damage type, so it can't
    use the bare ``(desc, root)`` shape the other taggers use. Returns a
    function with the standard ``(desc_value, root)`` signature for
    ``scan_entity_dir``.

    ``mining_laser_config`` is the user's "components" Tag Builder config
    (not "ship_weapons") -- mining lasers live in ships/weapons/ alongside
    combat weapons but aren't combat weapons themselves (#266), so they're
    tagged with the component Type+Size shape instead of the damage-keyed
    ship-weapon shape.
    """
    cfg = config or DEFAULT_TAG_CONFIGS.get("ship_weapons")
    mining_cfg_src = mining_laser_config or DEFAULT_TAG_CONFIGS.get("components")
    mining_tag_cfg = _build_mining_laser_tag_cfg(mining_cfg_src)

    def _tag(desc_value: str, root: ET.Element | None = None) -> str | None:
        if cfg is None or render_tag is None or root is None:
            return None

        # Size: prefer the entity class name attribute on root (matches
        # how _extract_item_size works elsewhere in this script). Fall
        # back to a Size: N line in the description.
        size = None
        name_attr = root.get("Name") or root.get("name") or ""
        m = re.search(r"_S0*(\d+)_", name_attr)
        if m:
            size = str(int(m.group(1)))
        if not size:
            ds = _SIZE_LINE_RE.search(desc_value)
            if ds:
                size = ds.group(1)

        # Damage type: largest non-zero damage entry in the ammo record.
        # ammo_lookup is keyed by ammoParamsRecord GUID; SAmmoContainer-
        # ComponentParams on the weapon root holds the GUID.
        damage_label = ""
        try:
            ammo_container = root.find(".//SAmmoContainerComponentParams")
        except Exception:
            ammo_container = None
        ammo_id = ammo_container.get("ammoParamsRecord") if ammo_container is not None else None
        if ammo_id and ammo_id != "00000000-0000-0000-0000-000000000000":
            ammo_root = ammo_lookup.get(ammo_id)
            if ammo_root is not None:
                try:
                    total, breakdown = _ammo_damage_breakdown(ammo_root)
                except Exception:
                    breakdown = {}
                if breakdown:
                    damage_label = max(breakdown.items(), key=lambda kv: kv[1])[0]
                    # Translate the generator's compact label ("Phys",
                    # "Distort", "Bio") into the full English mapping key
                    # ("Physical", "Distortion", "Biochemical") that the
                    # Tag Builder's mapping editor exposes to users.
                    damage_label = DAMAGE_LABEL_TO_MAPPING_KEY.get(
                        damage_label, damage_label
                    )

        # Require a resolvable damage label. Items in ships/weapons/ that
        # lack a damage breakdown — EMP devices, tractor / towing beams —
        # would otherwise emit a size-only tag like ``[S1]`` that's
        # meaningless next to the entity's own name. Skip those. Mining
        # lasers are the one exception: they're not combat weapons (no
        # damage breakdown) but ARE a real component type with a real
        # Size, so tag them via the component Type+Size shape instead of
        # skipping outright (#266).
        if not damage_label:
            return _mining_laser_component_tag(desc_value, root, mining_tag_cfg)
        out = render_tag(cfg, {"damage": damage_label, "size": size or ""})
        return out or None

    return _tag


def _mission_loc_key(root: ET.Element) -> str | None:
    """Extract the mission description localization key from MissionBrokerEntry XML.

    Missions store the localization key in the 'description' attribute of the root element.
    """
    desc = root.get("description", "")
    if desc.startswith("@") and not _is_sentinel_loc_ref(desc):
        return desc.lstrip("@")
    return None


# Loc-key tokens that flag a mission as on-foot / first-person. Lowercase
# substring match against the loc_key. CIG's own naming convention puts these
# in the key whenever the mission is FPS-themed (e.g.
# ``BountyHuntersGuild_FPS_Nyx``, ``vaughn_assassination_FPS_UGF_legal_…``,
# ``GoblinG_Crusader_RecoverCargoFPS_L_Title``). UGF = Underground Facility,
# always FPS. ``ugf`` is matched as a standalone token via word-boundary check
# below to avoid false-positives on substrings like ``frugfrog``.
_FPS_TOKENS = (
    "_fps_", "fps_", "_fps", "fpsmine",
    "_ugf_", "ugf_", "_ugf",
    "_onfoot_", "onfoot_", "_onfoot",
    "_foot_",
)

# Tokens that flag the mission also requires ship transport ON TOP OF the
# FPS work. Cargo recovery / salvage / hauling missions take the player
# in on foot to deal with hostiles + retrieve goods, then back out by ship
# to drop the cargo at a freight elevator (typical "RecoverCargoFPS"
# pattern). Combined with an FPS marker, this promotes the classification
# from ``FPS`` to ``FPS & Ship``.
_FPS_PLUS_SHIP_TOKENS = (
    "recovercargo", "cargo_recover",
    "salvage", "hauling",
    "freight",
)


def _classify_mission_engagement(loc_key: str | None) -> str:
    """Classify a mission as FPS / Ship / FPS & Ship from its loc_key.

    Conservative defaults — when in doubt, classify as ``Ship`` (the most
    common SC mission category and the safer mis-classification: a player
    who's expecting ship combat and gets dropped into FPS will reload and
    re-prep, but the inverse is rare in this dataset).

    Rules (applied in order):

    1. No FPS marker in the key → ``Ship``
    2. FPS marker present + cargo / salvage / freight token also present
       → ``FPS & Ship`` (mission needs FPS gear AND a ship for transport)
    3. FPS marker present, no transport token → ``FPS``
    """
    if not loc_key:
        return "Ship"

    key_lower = loc_key.lower()

    has_fps = any(tok in key_lower for tok in _FPS_TOKENS)
    if not has_fps:
        return "Ship"

    has_transport = any(tok in key_lower for tok in _FPS_PLUS_SHIP_TOKENS)
    if has_transport:
        return "FPS & Ship"

    return "FPS"


# #166: pickup→dropoff route appended to haul/delivery mission TITLES.
# Captures a ~mission(Var|Modifier) token: group 1 is the variable name,
# group 2 (optional) the "|Modifier" display tail the body uses.
_ROUTE_TOKEN_RE = re.compile(r"~mission\(\s*([A-Za-z][A-Za-z0-9_]*)\s*(\|[^)]*)?\)")


def _route_token_role(var: str) -> str | None:
    """Classify a ~mission token variable as a route endpoint, or None.

    ``Location*`` / ``Pickup*`` are pickups (from); ``Destination*`` /
    ``Dropoff*`` are dropoffs (to). Case-insensitive; everything else
    (TargetName, System, Item, ...) is not a route endpoint.
    """
    v = var.lower()
    if v.startswith("location") or v.startswith("pickup"):
        return "from"
    if v.startswith("destination") or v.startswith("dropoff"):
        return "to"
    return None


# Title-key families that carry a pickup→dropoff route. HaulCargo + Delivery
# (from #166) plus Courier (2.1 Mission-Titles feature). Courier runs are
# usually single-pickup / multi-dropoff, which the derivation renders as
# "from <pickup>".
_ROUTE_TITLE_KEY_TOKENS = ("haulcargo", "delivery", "courier")


def _is_route_title(title_key: str) -> bool:
    """True for a haul / delivery / courier mission title (route-eligible)."""
    low = title_key.lower()
    return any(tok in low for tok in _ROUTE_TITLE_KEY_TOKENS)


def _title_has_route_token(title: str) -> bool:
    """True if *title* already shows a from/to route token.

    Some CIG base titles embed the location themselves (e.g. CFP delivery
    titles read ``...at ~mission(Destination)``). When they do, appending our
    own route would double it, so the caller skips those.
    """
    if not title:
        return False
    return any(
        _route_token_role(m.group(1)) is not None
        for m in _ROUTE_TOKEN_RE.finditer(title)
    )


# Loc-key prefixes the ~mission(CargoGradeToken) title token resolves through.
_CARGO_GRADE_KEY_PREFIXES = ("HaulCargo_CargoGrade_", "HaulCargo_CargoScale_")


def _size_abbreviation_overrides(loc, shortened_sizes: frozenset = frozenset()) -> dict:
    """Loc-key overrides that shorten cargo-grade size words (#200 follow-up).

    Opted in via the single "Shorten cargo sizes" master checkbox
    (`TagConfig.shortened_sizes` — all-or-nothing, not per-size). For sizes
    in *shortened_sizes*, the grade words a haul title's
    ``~mission(CargoGradeToken)`` resolves through are abbreviated at the
    source ("Extra Small" -> "XS") by overriding the
    ``HaulCargo_CargoGrade_*`` / ``CargoScale_*`` loc keys. Exact value
    match only, so an unmapped grade passes through untouched.
    """
    out: dict = {}
    if not shortened_sizes:
        return out
    for key, value in (loc or {}).items():
        if key.startswith(_CARGO_GRADE_KEY_PREFIXES) and value in shortened_sizes:
            short = SIZE_ABBREV_BY_WORD.get(value)
            if short:
                out[key] = short
    return out


# Canonical route-endpoint family: Location / Destination plus their numbered
# siblings (Destination1, Location2, ...). Deliberately anchored, not a bare
# startswith: that also matched vars like a hypothetical LocationName, which
# must copy the body token verbatim (#200).
_CANONICAL_ENDPOINT_RE = re.compile(r"(?i)^(location|destination)\d*$")


def _title_route_token(var: str, body_token: str, location_detail: str = "address") -> str:
    """Render a route endpoint for a mission TITLE.

    For the canonical ``Location`` / ``Destination`` family (including the
    numbered ``Destination1``-style siblings) emit the configurable modifier:
    ``|Address`` (full address, the default; it is what the bodies themselves
    resolve, so it never falls back to raw variable text in-game) or ``|name``
    (short place name; fails to resolve for some mission instances, #200).
    Any other endpoint variable (Pickup*/Dropoff*) copies the exact token the
    body uses, which the game is guaranteed to resolve.
    """
    if _CANONICAL_ENDPOINT_RE.match(var):
        mod = "name" if location_detail == "name" else "Address"
        return f"~mission({var}|{mod})"
    return body_token


def _expand_nested_route_vars(var: str, loc, cache=None) -> tuple[dict, dict]:
    """Endpoints hidden behind a bare ``~mission(<var>)`` loc-token indirection.

    CIG hides haul endpoints one level down: a body says
    ``~mission(SingleToMultiToken)`` and the game resolves it to one of the
    loc keys ending ``_SingleToMultiToken`` (``HaulCargo_2/3/4_...`` for
    2/3/4 drop-offs), whose text holds the real ``~mission(Destination|...)``
    tokens (#200). Returns ``(from_tokens, to_tokens)`` limited to variables
    present in EVERY candidate expansion, so a shared title only references
    variables that resolve no matter which variant an instance uses. Only
    ``*Token``-suffixed vars are expanded (CIG's naming for these
    indirections); anything else returns empty.
    """
    if cache is not None and var in cache:
        return cache[var]
    from_tokens: dict[str, str] = {}
    to_tokens: dict[str, str] = {}
    if loc and var.lower().endswith("token"):
        suffix = "_" + var
        candidates = [v for k, v in loc.items() if k.endswith(suffix)]
        per_from: list[dict[str, str]] = []
        per_to: list[dict[str, str]] = []
        for text in candidates:
            frm: dict[str, str] = {}
            to: dict[str, str] = {}
            for m in _ROUTE_TOKEN_RE.finditer(text or ""):
                v2 = m.group(1)
                role = _route_token_role(v2)
                if role is None:
                    continue
                token = f"~mission({v2}{m.group(2) or ''})"
                (frm if role == "from" else to).setdefault(v2, token)
            per_from.append(frm)
            per_to.append(to)
        # Strict intersection: a variant without the var means the var is not
        # guaranteed to register, so the shared title must not reference it.
        if per_from:
            common_f = set(per_from[0])
            common_t = set(per_to[0])
            for d in per_from[1:]:
                common_f &= set(d)
            for d in per_to[1:]:
                common_t &= set(d)
            from_tokens = {v: t for v, t in per_from[0].items() if v in common_f}
            to_tokens = {v: t for v, t in per_to[0].items() if v in common_t}
    result = (from_tokens, to_tokens)
    if cache is not None:
        cache[var] = result
    return result


def _agreed_endpoint_tokens(per_body: list[dict]) -> dict:
    """Intersect per-body endpoint vars; bodies with none on this side abstain.

    Different pooled bodies may name the same endpoint differently
    (``Location`` vs ``Location1``); a title token must resolve for every
    variant, so only vars every contributing body agrees on survive. Bodies
    with no vars on a side don't veto: several CIG haul descs are pure
    ``~mission(Contractor|...)`` indirections whose resolved text carries the
    endpoints, invisible to a static scan; treating them as vetoes would strip
    routes that demonstrably resolve in-game. First body's order/tokens win,
    except that a var some agreeing bodies write bare and others with
    ``|Address`` takes the ``|Address`` form (#522): the bodies are
    sorted, and pooled bodies differ in their greetings, so the first one's
    form was down to which greeting sorts first.
    """
    if not per_body:
        return {}
    common = set(per_body[0])
    for d in per_body[1:]:
        common &= set(d)
    agreed = {}
    for var, token in per_body[0].items():
        if var not in common:
            continue
        forms = {d[var] for d in per_body}
        address = f"~mission({var}|Address)"
        if address in forms and f"~mission({var})" in forms:
            token = address
        agreed[var] = token
    return agreed


def _derive_route_fragment(desc_bodies: list[str], cfg=None, loc=None, expand_cache=None) -> str:
    """Build the route CORE for a haul/delivery/courier title (no separator,
    no placement; the caller places it via ``apply_mission_title``).

    Returns "" when no route applies. Per side (from/to), the endpoint
    variables are those every contributing body agrees on (see
    ``_agreed_endpoint_tokens``), after expanding one level of bare
    ``~mission(*Token)`` indirection against *loc* (see
    ``_expand_nested_route_vars``). Shapes (#200 rework):

    - one var per side              → ``<from> <arrow> <to>``   (A→B)
    - several vars on a side        → comma-separated list
      (single-to-multi: ``A > B, C``; multi-to-single: ``B, C > A``)
    - one side empty                → ``from <x>`` / ``to <y>``
    - both sides empty              → omitted

    The arrow and the Location/Destination modifier come from *cfg* (the
    mission_titles TagConfig). A token is only emitted when its variable
    appears in (or behind) a body, so the game resolves it (no raw
    ``~mission(...)`` text leaks into a title).
    """
    arrow = getattr(cfg, "route_arrow", "gt") if cfg is not None else "gt"
    detail = getattr(cfg, "location_detail", "address") if cfg is not None else "address"
    # Per body: var name -> the exact ~mission(...) token string first seen.
    per_body_from: list[dict[str, str]] = []
    per_body_to: list[dict[str, str]] = []
    # Sorted, because the first body's order and token text win (see
    # _agreed_endpoint_tokens) and callers build the list from a set, whose
    # order changes with every run's string hashing. Unsorted, three courier
    # titles flipped between the bare and |Address forms of Pickup1 and
    # Dropoff1 from one generation to the next (#522); a var some
    # bodies write bare and others with |Address now takes |Address whatever
    # the order.
    for body in sorted(b for b in desc_bodies if b):
        frm: dict[str, str] = {}
        to: dict[str, str] = {}
        for m in _ROUTE_TOKEN_RE.finditer(body):
            var = m.group(1)
            role = _route_token_role(var)
            token = f"~mission({var}{m.group(2) or ''})"
            if role == "from":
                frm.setdefault(var, token)
            elif role == "to":
                to.setdefault(var, token)
            elif not m.group(2):
                nested_from, nested_to = _expand_nested_route_vars(var, loc, expand_cache)
                for v, t in nested_from.items():
                    frm.setdefault(v, t)
                for v, t in nested_to.items():
                    to.setdefault(v, t)
        if frm:
            per_body_from.append(frm)
        if to:
            per_body_to.append(to)

    from_tokens = _agreed_endpoint_tokens(per_body_from)
    to_tokens = _agreed_endpoint_tokens(per_body_to)
    if not from_tokens and not to_tokens:
        return ""
    from_str = ", ".join(
        _title_route_token(v, t, detail) for v, t in from_tokens.items()
    )
    to_str = ", ".join(
        _title_route_token(v, t, detail) for v, t in to_tokens.items()
    )
    if not render_route:
        return ""
    return render_route(
        from_str, to_str, arrow, len(from_tokens) > 1, len(to_tokens) > 1
    )


def _resource_amount(amount_el: ET.Element) -> str | None:
    """Extract the numeric value from a resourceAmountPerSecond element."""
    unit = amount_el.find(".//SPowerSegmentResourceUnit")
    if unit is not None:
        return unit.get("units")
    std = amount_el.find(".//SStandardResourceUnit")
    if std is not None:
        return std.get("standardResourceUnits")
    micro = amount_el.find(".//SMicroResourceUnit")
    if micro is not None:
        return micro.get("microResourceUnits")
    return None


def _find_resource(root: ET.Element, resource: str) -> str | None:
    """
    Find the amount/s for a given resource anywhere in the resource network,
    searching both Generation and Conversion delta types.

    For Conversion deltas, checks both <consumption> and <generation> children.
    """
    for delta_type in ("ItemResourceDeltaGeneration", "ItemResourceDeltaConversion", "ItemResourceDeltaConsumption"):
        for delta in root.iter(delta_type):
            for child in delta:
                if child.get("resource") == resource:
                    val = _resource_amount(child)
                    if val is not None:
                        return val
    return None


def _fire_rate(root: ET.Element) -> str | None:
    """Return the primary fire rate found in weapon fire actions.

    Searches in priority order:
    1. Default or primary fire mode (if marked)
    2. Highest fire rate if multiple modes exist
    """
    fire_rates = []  # List of (rate_value, is_primary)

    try:
        for el in root.iter():
            if "WeaponActionFire" in el.tag:
                fr = el.get("fireRate")
                if not fr:
                    continue

                try:
                    v = float(fr)
                    if v <= 0:
                        continue

                    # Check if this is marked as default/primary
                    is_default = el.get("default") == "1" or el.get("isDefault") == "true"
                    action_type = el.get("actionType", "")
                    is_primary = (is_default or "primary" in action_type.lower())

                    fire_rates.append((v, is_primary))
                except (ValueError, TypeError):
                    pass
    except Exception:
        pass

    if not fire_rates:
        return None

    # Sort by primary first, then by rate (highest)
    fire_rates.sort(key=lambda x: (-int(x[1]), -x[0]))
    return str(fire_rates[0][0])


_FIRE_MODE_LABELS = {
    "rapid": "Auto", "single": "Semi-Auto", "burst": "Burst",
    "charge": "Charge", "shotgun": "Shotgun",
}


def _fire_modes(root: ET.Element, loc: dict | None = None) -> list[str]:
    names = []
    for el in root.iter():
        if "WeaponActionFire" in el.tag:
            # Prefer a clean label from the raw name attribute
            raw_name = (el.get("name") or "").strip()
            label = _t(_FIRE_MODE_LABELS.get(raw_name.lower(), ""))
            if not label:
                # Try localized name, stripping brackets. Skip CIG sentinel
                # loc-keys (e.g. @LOC_PLACEHOLDER) — they resolve to literal
                # ``<= PLACEHOLDER =>`` strings that should not surface in
                # the in-game stats list.
                loc_key = el.get("localisedName", "")
                if _is_sentinel_loc_ref(loc_key):
                    continue
                if loc_key.startswith("@") and loc is not None:
                    label = (loc.get(loc_key[1:]) or raw_name or "").strip("[] ")
                else:
                    label = raw_name or loc_key.strip("[] ")
            if label and not _is_placeholder_text(label) and label not in names:
                names.append(label)
    return names


_DAMAGE_TYPES = ("DamagePhysical", "DamageEnergy", "DamageDistortion",
                 "DamageThermal", "DamageBiochemical", "DamageStun")
_DAMAGE_LABELS = {"DamagePhysical": "Phys", "DamageEnergy": "Energy",
                  "DamageDistortion": "Distort", "DamageThermal": "Thermal",
                  "DamageBiochemical": "Bio", "DamageStun": "Stun"}


def _ammo_damage(ammo_root: ET.Element) -> float:
    """Sum all damage types from the ammo's DamageInfo element."""
    total = 0.0
    for info in ammo_root.iter("DamageInfo"):
        for attr in _DAMAGE_TYPES:
            try:
                total += float(info.get(attr, 0))
            except ValueError:
                pass
    return total


def _ammo_damage_breakdown(ammo_root: ET.Element) -> tuple[float, dict]:
    """Return (total_damage, {label: amount}) for non-zero damage types.

    Only reads the primary <damage> element, not damage drop-off values.
    """
    totals: dict[str, float] = {}
    # Find the primary damage element (direct child of projectile params, not drop-off)
    damage_elem = ammo_root.find(".//damage")
    if damage_elem is not None:
        for info in damage_elem.iter("DamageInfo"):
            for attr in _DAMAGE_TYPES:
                try:
                    v = float(info.get(attr, 0))
                    if v:
                        lbl = _DAMAGE_LABELS[attr]
                        totals[lbl] = totals.get(lbl, 0.0) + v
                except ValueError:
                    pass
    else:
        # Fallback: look for DamageInfo that's NOT inside damageDropParams
        for info in ammo_root.iter("DamageInfo"):
            # Skip DamageInfo elements inside damageDropParams
            parent_tags = set()
            node = info
            while node is not None:
                parent_tags.add(node.tag)
                node = None  # ElementTree doesn't support parent traversal easily
            for attr in _DAMAGE_TYPES:
                try:
                    v = float(info.get(attr, 0))
                    if v:
                        lbl = _DAMAGE_LABELS[attr]
                        totals[lbl] = totals.get(lbl, 0.0) + v
                except ValueError:
                    pass
            break  # Only use the first DamageInfo found
    return sum(totals.values()), totals


# ── Per-type stat generators ──────────────────────────────────────────────────

def enhancements_shield(root: ET.Element) -> str:
    el = _find(root, "SCItemShieldGeneratorParams")
    if el is None:
        return ""
    hp      = el.get("MaxShieldHealth")
    regen   = el.get("MaxShieldRegen")
    downed  = el.get("DownedRegenDelay")
    damaged = el.get("DamagedRegenDelay")
    pwr     = _find_resource(root, "Power")
    comp_hp = _attr(root, "SHealthComponentParams", "Health")
    em_sig  = _attr(root, "EMSignature", "nominalSignature")
    ir_sig  = _attr(root, "IRSignature", "nominalSignature")

    # ShieldResistance is a 6-entry array under SCItemShieldGeneratorParams.
    # Order is inferred from the standard SC damage-type ordering used elsewhere
    # in the codebase (Phys, Energy, Distortion, Thermal, Bio, Stun) — index 0
    # consistently shows mild positive resistance (~0–25%) and index 1 shows
    # negative values (vulnerability), which matches SC's "energy shreds
    # shields, physical penetrates partially" mechanic. Each entry has Max/Min
    # spanning the power-allocation range (no power → full power). We expose
    # the two players actually engage with: physical and energy.
    resist_entries = list(el.findall("ShieldResistance/SShieldResistance"))

    def _resist_pct(idx: int) -> str | None:
        if idx >= len(resist_entries):
            return None
        e = resist_entries[idx]
        try:
            mn = float(e.get("Min", "0")) * 100
            mx = float(e.get("Max", "0")) * 100
        except (TypeError, ValueError):
            return None
        if mn == 0 and mx == 0:
            return None
        # Lower bound first for readability ("−77% – −26%" reads top-down).
        lo, hi = (mn, mx) if mn <= mx else (mx, mn)
        return f"{lo:+.0f}% – {hi:+.0f}%"

    lines = []
    if hp is not None or regen is not None:
        lines.append(f"{_t('Max HP')}: {_fmt(hp)}  |  {_t('Regen')}: {_fmt(regen, ' HP/s')}")
    delays = []
    if downed  is not None: delays.append(f"{_t('Downed Delay')}: {_fmt(downed, 's', 1)}")
    if damaged is not None: delays.append(f"{_t('Damaged Delay')}: {_fmt(damaged, 's', 1)}")
    if delays:
        lines.append("  |  ".join(delays))

    phys_resist = _resist_pct(0)
    energy_resist = _resist_pct(1)
    if phys_resist or energy_resist:
        parts = []
        if phys_resist: parts.append(f"{_t('Phys')}: {phys_resist}")
        if energy_resist: parts.append(f"{_t('Energy')}: {energy_resist}")
        lines.append("Resist:  " + "  |  ".join(parts))

    if em_sig is not None or ir_sig is not None:
        parts = []
        if em_sig is not None: parts.append(f"{_t('EM')}: {_fmt(em_sig)}")
        if ir_sig is not None: parts.append(f"{_t('IR')}: {_fmt(ir_sig)}")
        lines.append("Signatures:  " + "  |  ".join(parts))

    if pwr is not None:
        lines.append(f"{_t('Power Draw')}: {_fmt(pwr, ' PU/s')}")
    if comp_hp is not None:
        lines.append(f"{_t('Component HP')}: {_fmt(comp_hp)}")
    return "\\n".join(lines)


def enhancements_missile(root: ET.Element) -> str:
    """Extract missile/rocket/bomb enhancements: velocity, guidance, seeker type, lock ranges, tracking range,
    turn rate, detonation mode, proximity fuse range, G-force, acceleration, damage, blast radius,
    effective range, EM/IR signature, and component HP."""
    lines = []

    try:
        # Primary missile params container
        for el in root.iter():
            try:
                # Missile velocity and lifetime
                if "missile" in el.tag.lower() or "projectile" in el.tag.lower():
                    velocity = el.get("speed") or el.get("velocity") or el.get("initialVelocity")
                    if velocity and velocity != "0":
                        try:
                            vel_val = float(velocity)
                            if vel_val > 0:
                                lines.append(f"{_t('Velocity')}: {vel_val:,.0f} m/s")
                        except (ValueError, TypeError):
                            pass

                    lifetime = el.get("lifetime") or el.get("maxLifetime") or el.get("burnTime")
                    if lifetime and lifetime != "0":
                        try:
                            life_val = float(lifetime)
                            if life_val > 0:
                                lines.append(f"{_t('Lifetime')}: {life_val:.2f}s")
                        except (ValueError, TypeError):
                            pass

                # Guidance and tracking parameters
                if "guidance" in el.tag.lower() or "tracking" in el.tag.lower():
                    guidance_type = el.get("guidanceType") or el.get("type") or el.tag.replace("Guidance", "").replace("Tracking", "")
                    if guidance_type and "none" not in guidance_type.lower():
                        lines.append(f"{_t('Guidance')}: {guidance_type}")

                    # Seeker type (passive vs active)
                    seeker_type = el.get("seekerType") or el.get("seekerMode")
                    if seeker_type and "none" not in seeker_type.lower():
                        lines.append(f"{_t('Seeker')}: {seeker_type}")

                    # Lock-on time (how long to acquire lock)
                    lock_time = el.get("lockTime") or el.get("lockOnTime") or el.get("lockAcquisitionTime")
                    if lock_time and lock_time != "0":
                        try:
                            time_val = float(lock_time)
                            if time_val > 0:
                                lines.append(f"{_t('Lock Time')}: {time_val:.2f}s")
                        except (ValueError, TypeError):
                            pass

                    # Minimum lock range
                    min_lock = el.get("minLockRange") or el.get("minimumLockRange")
                    if min_lock and min_lock != "0":
                        try:
                            min_val = float(min_lock) / 1000  # Convert to km
                            if min_val > 0:
                                lines.append(f"{_t('Min Lock Range')}: {min_val:,.1f} km")
                        except (ValueError, TypeError):
                            pass

                    # Maximum lock range
                    max_lock = el.get("maxLockRange") or el.get("lockOnRange") or el.get("launchRange")
                    if max_lock and max_lock != "0":
                        try:
                            max_val = float(max_lock) / 1000  # Convert to km
                            if max_val > 0:
                                lines.append(f"{_t('Max Lock Range')}: {max_val:,.1f} km")
                        except (ValueError, TypeError):
                            pass

                    # Tracking range (how far missile can follow locked target)
                    track_range = el.get("trackingRange") or el.get("engagementRange") or el.get("maxEngagementRange")
                    if track_range and track_range != "0":
                        try:
                            track_val = float(track_range) / 1000  # Convert to km
                            if track_val > 0:
                                lines.append(f"{_t('Tracking Range')}: {track_val:,.1f} km")
                        except (ValueError, TypeError):
                            pass

                    # Proximity fuse range (detonation distance from target)
                    prox_range = el.get("proximityFuseRange") or el.get("detonationRange") or el.get("fuseRange")
                    if prox_range and prox_range != "0":
                        try:
                            prox_val = float(prox_range)
                            if prox_val > 0:
                                lines.append(f"{_t('Proximity Range')}: {prox_val:,.0f} m")
                        except (ValueError, TypeError):
                            pass

                    # Turn rate / Max G-force for guided missiles
                    max_g = el.get("maxGForce") or el.get("maxAcceleration") or el.get("maxG")
                    if max_g and max_g != "0":
                        try:
                            g_val = float(max_g)
                            if g_val > 0:
                                lines.append(f"{_t('Max G-Force')}: {g_val:.1f}G")
                        except (ValueError, TypeError):
                            pass

                    turn_rate = el.get("turnRate") or el.get("maxTurnRate") or el.get("angularVelocity")
                    if turn_rate and turn_rate != "0":
                        try:
                            turn_val = float(turn_rate)
                            if turn_val > 0:
                                lines.append(f"{_t('Turn Rate')}: {turn_val:.1f}°/s")
                        except (ValueError, TypeError):
                            pass

                    # Detonation mode
                    detonation = el.get("detonationMode") or el.get("fuseMode") or el.get("detonationType")
                    if detonation and "none" not in detonation.lower():
                        lines.append(f"{_t('Detonation')}: {detonation}")

                # Acceleration / Thrust
                if "propulsion" in el.tag.lower() or "thruster" in el.tag.lower() or "engine" in el.tag.lower():
                    accel = el.get("acceleration") or el.get("maxAcceleration") or el.get("thrust")
                    if accel and accel != "0":
                        try:
                            accel_val = float(accel)
                            if accel_val > 0:
                                lines.append(f"{_t('Acceleration')}: {accel_val:,.1f} m/s²")
                        except (ValueError, TypeError):
                            pass

                # Fuel/propellant for rockets and missiles
                if "propellant" in el.tag.lower() or "fuel" in el.tag.lower():
                    fuel_amount = el.get("amount") or el.get("fuelAmount")
                    if fuel_amount and fuel_amount != "0":
                        try:
                            fuel_val = float(fuel_amount)
                            if fuel_val > 0:
                                lines.append(f"{_t('Fuel')}: {fuel_val:.1f}s")
                        except (ValueError, TypeError):
                            pass
            except Exception:
                pass

        # Lock range (min / max) — actual attribute names on <targetingParams>
        # are `lockRangeMin` / `lockRangeMax` (in meters), not the speculative
        # `minLockRange` / `maxLockRange` the loop above tries. Pull them
        # directly so this stat actually shows up.
        lock_min = _attr(root, "targetingParams", "lockRangeMin")
        lock_max = _attr(root, "targetingParams", "lockRangeMax")
        try:
            lmn = float(lock_min) if lock_min else None
        except (ValueError, TypeError):
            lmn = None
        try:
            lmx = float(lock_max) if lock_max else None
        except (ValueError, TypeError):
            lmx = None

        def _fmt_range_m(v: float) -> str:
            return f"{v / 1000:,.1f} km" if v >= 1000 else f"{v:,.0f} m"

        if lmn is not None and lmn > 0 and lmx is not None and lmx > 0:
            lines.append(f"{_t('Lock Range')}: {_fmt_range_m(lmn)} – {_fmt_range_m(lmx)}")
        elif lmn is not None and lmn > 0:
            lines.append(f"{_t('Min Lock Range')}: {_fmt_range_m(lmn)}")
        elif lmx is not None and lmx > 0:
            lines.append(f"{_t('Max Lock Range')}: {_fmt_range_m(lmx)}")

        # Arming — `armTime` (seconds before warhead arms) and
        # `explosionSafetyDistance` (meters within which the missile won't
        # detonate, near-launcher safety) live on <SCItemMissileParams>.
        # Practical min arming distance ≈ armTime × cruise speed; surface
        # both raw values plus the computed distance so players can compare
        # missiles meaningfully.
        arm_time = _attr(root, "SCItemMissileParams", "armTime")
        safety_dist = _attr(root, "SCItemMissileParams", "explosionSafetyDistance")
        cruise_speed = _attr(root, "GCSParams", "linearSpeed")

        try:
            arm_t = float(arm_time) if arm_time else None
        except (ValueError, TypeError):
            arm_t = None
        try:
            safety = float(safety_dist) if safety_dist else None
        except (ValueError, TypeError):
            safety = None
        try:
            speed = float(cruise_speed) if cruise_speed else None
        except (ValueError, TypeError):
            speed = None

        arm_parts = []
        if arm_t and arm_t > 0:
            arm_parts.append(f"{_t('Arm Time')}: {arm_t:.1f}s")
        if arm_t and arm_t > 0 and speed and speed > 0:
            arm_dist = arm_t * speed
            arm_parts.append(f"{_t('Arm Dist')}: {_fmt_range_m(arm_dist)}")
        if safety and safety > 0:
            arm_parts.append(f"{_t('Min Detonate')}: {safety:,.0f} m")
        if arm_parts:
            lines.append("  |  ".join(arm_parts))

        # Damage (inherited from base weapon/ammo structure)
        damage_info = _find(root, "DamageInfo")
        if damage_info is not None:
            total_dmg, breakdown = _ammo_damage_breakdown(root)
            if total_dmg and total_dmg > 0:
                type_str = ""
                if breakdown and len(breakdown) == 1:
                    type_str = f" ({_t(list(breakdown.keys())[0])})"
                elif breakdown and len(breakdown) > 1:
                    type_str = " (" + " / ".join(f"{_t(lbl)}: {v:.1f}" for lbl, v in breakdown.items()) + ")"
                lines.append(f"{_t('Damage')}: {_fmt(total_dmg, '', 1)}{type_str}")

        # Blast radius (warhead explosion radius)
        blast = _attr(root, "ExplosionParams", "maxRadius")
        if not blast:
            blast = _attr(root, "ExplosionParams", "minRadius")
        if not blast:
            blast = _attr(root, "Warhead", "blastRadius")
        if not blast:
            blast = _attr(root, "DamageInfo", "DamageDropOffEnd")
        if blast:
            try:
                blast_val = float(blast)
                if blast_val > 0:
                    lines.append(f"{_t('Blast Radius')}: {blast_val:,.0f} m")
            except (ValueError, TypeError):
                pass

        # Effective range (calculated or stored)
        eff_range = _attr(root, "ProjectileParams", "effectiveRange")
        if eff_range and eff_range != "0":
            try:
                eff_val = float(eff_range) / 1000  # Convert to km
                if eff_val > 0:
                    lines.append(f"{_t('Effective Range')}: {eff_val:,.1f} km")
            except (ValueError, TypeError):
                pass

        # EM and IR signatures (how detectable the missile is)
        em_sig = _attr(root, "EMSignature", "nominalSignature")
        if em_sig and em_sig != "0":
            try:
                em_val = float(em_sig)
                if em_val > 0:
                    lines.append(f"{_t('EM Signature')}: {em_val:,.0f}")
            except (ValueError, TypeError):
                pass

        ir_sig = _attr(root, "IRSignature", "nominalSignature")
        if ir_sig and ir_sig != "0":
            try:
                ir_val = float(ir_sig)
                if ir_val > 0:
                    lines.append(f"{_t('IR Signature')}: {ir_val:,.0f}")
            except (ValueError, TypeError):
                pass

        # Component HP
        comp_hp = _attr(root, "SHealthComponentParams", "Health")
        if comp_hp is not None:
            lines.append(f"{_t('Component HP')}: {_fmt(comp_hp)}")
    except Exception:
        pass

    return "\\n".join(lines) if lines else ""


def enhancements_bomb_rack(root: ET.Element) -> str:
    """Extract bomb-rack enhancements: size, grade, slot count, health."""
    # Bomb racks nest their Localization inside SAttachableComponentParams/AttachDef
    attach = _find(root, "SAttachableComponentParams")
    if attach is None:
        return ""
    ad = attach.find("AttachDef")
    if ad is None:
        return ""

    size = ad.get("Size", "")
    grade = ad.get("Grade", "")

    # Count bomb slots from SCItemMissileRackParams/slotTags
    rack = _find(root, "SCItemMissileRackParams")
    slot_count = 0
    if rack is not None:
        slot_tags = rack.find("slotTags")
        if slot_tags is not None:
            slot_count = len(list(slot_tags.findall("String")))

    comp_hp = _attr(root, "SHealthComponentParams", "Health")

    lines = []
    if size:
        lines.append(f"{_t('Size')}: S{size}")
    if grade:
        lines.append(f"{_t('Grade')}: {grade}")
    if slot_count > 0:
        lines.append(f"{_t('Bomb Slots')}: {slot_count}")
    if comp_hp:
        lines.append(f"{_t('Component HP')}: {_fmt(comp_hp)}")
    return "\\n".join(lines) if lines else ""


def enhancements_radar(root: ET.Element) -> str:
    """Extract radar/sensor stats.

    Detection range itself isn't stored as a flat value — the shared params
    record (`radarsystem/vehicleradarsystemsharedparams.xml`) sets both
    maxPassiveDistance and maxActiveDistance to 0 (unlimited) and leaves
    actual range to a runtime sensitivity × signature × atmospheric
    formula. We surface the per-radar values that ARE meaningful and
    intuitive: aim-assist target acquisition range, ping cooldown, what
    detection modes the radar permits, and the standard power/health pair.
    Abstract sensitivity/piercing scalars are intentionally dropped — they
    require knowing CIG's internal math to interpret.
    """
    lines = []

    # Aim-assist auto-target acquisition range (meters). Varies per radar
    # 585–3588m; useful proxy for "how far this radar can lock targets for
    # gimbal aim assist" even though it's not pure detection range.
    for el in root.iter("aimAssist"):
        min_dist = el.get("distanceMinAssignment")
        max_dist = el.get("distanceMaxAssignment")
        try:
            min_v = float(min_dist) if min_dist else None
            max_v = float(max_dist) if max_dist else None
        except (TypeError, ValueError):
            min_v = max_v = None
        if min_v is not None and max_v is not None and max_v > 0:
            lines.append(f"{_t('Aim Assist Range')}: {min_v:,.0f}–{max_v:,.0f} m")
        break

    # Ping cooldown (seconds between active radar pings).
    for el in root.iter("pingProperties"):
        cd = el.get("cooldownTime")
        if cd:
            try:
                cd_v = float(cd)
                lines.append(f"{_t('Ping Cooldown')}: {cd_v:.1f}s")
            except (TypeError, ValueError):
                pass
        break

    # Passive/Active detection capability (which kinds of scanning the
    # radar supports — orthogonal to range, but useful for stealth-vs-
    # combat ship loadout decisions).
    passive_capable = False
    active_capable = False
    for el in root.iter("SCItemRadarSignatureDetection"):
        if el.get("permitPassiveDetection") == "1":
            passive_capable = True
        if el.get("permitActiveDetection") == "1":
            active_capable = True

    modes = []
    if passive_capable:
        modes.append("Passive")
    if active_capable:
        modes.append("Active")
    if modes:
        lines.append(f"{_t('Detection Mode')}: {' / '.join(modes)}")

    # Power consumption.
    pwr = _find_resource(root, "Power")
    if pwr is not None:
        lines.append(f"{_t('Power Draw')}: {_fmt(pwr, ' PU/s')}")

    # Component health.
    comp_hp = _attr(root, "SHealthComponentParams", "Health")
    if comp_hp is not None:
        lines.append(f"{_t('Component HP')}: {_fmt(comp_hp)}")

    return "\\n".join(lines) if lines else ""


def enhancements_cooler(root: ET.Element) -> str:
    cooling   = _find_resource(root, "Coolant")
    pwr       = _find_resource(root, "Power")
    comp_hp   = _attr(root, "SHealthComponentParams", "Health")
    em_sig    = _attr(root, "EMSignature", "nominalSignature")
    ir_sig    = _attr(root, "IRSignature", "nominalSignature")
    overheat  = _attr(root, "itemResourceParams", "overheatTemperature")

    lines = []
    if cooling is not None:
        lines.append(f"{_t('Cooling Rate')}: {_fmt(cooling, ' CR/s')}")
    if pwr is not None:
        lines.append(f"{_t('Power Draw')}: {_fmt(pwr, ' PU/s')}")
    if comp_hp is not None:
        lines.append(f"{_t('Component HP')}: {_fmt(comp_hp)}")
    if em_sig is not None or ir_sig is not None:
        parts = []
        if em_sig is not None: parts.append(f"{_t('EM')}: {_fmt(em_sig)}")
        if ir_sig is not None: parts.append(f"{_t('IR')}: {_fmt(ir_sig)}")
        lines.append("Signatures:  " + "  |  ".join(parts))
    if overheat is not None:
        try:
            if float(overheat) < _OVERHEAT_PLACEHOLDER:
                lines.append(f"{_t('Overheat Temp')}: {_fmt(overheat, 'K')}")
        except (ValueError, TypeError):
            lines.append(f"{_t('Overheat Temp')}: {_fmt(overheat, 'K')}")
    return "\\n".join(lines)


def enhancements_powerplant(root: ET.Element) -> str:
    gen       = _find_resource(root, "Power")
    comp_hp   = _attr(root, "SHealthComponentParams", "Health")
    em_sig    = _attr(root, "EMSignature", "nominalSignature")
    ir_sig    = _attr(root, "IRSignature", "nominalSignature")
    overheat  = _attr(root, "itemResourceParams", "overheatTemperature")
    distort   = _attr(root, "SDistortionParams", "Maximum")

    lines = []
    if gen is not None:
        lines.append(f"{_t('Power Output')}: {_fmt(gen, ' PU/s')}")
    if comp_hp is not None:
        lines.append(f"{_t('Component HP')}: {_fmt(comp_hp)}")
    if em_sig is not None or ir_sig is not None:
        parts = []
        if em_sig is not None: parts.append(f"{_t('EM')}: {_fmt(em_sig)}")
        if ir_sig is not None: parts.append(f"{_t('IR')}: {_fmt(ir_sig)}")
        lines.append("Signatures:  " + "  |  ".join(parts))
    if overheat is not None:
        try:
            if float(overheat) < _OVERHEAT_PLACEHOLDER:
                lines.append(f"{_t('Overheat Temp')}: {_fmt(overheat, 'K')}")
        except (ValueError, TypeError):
            lines.append(f"{_t('Overheat Temp')}: {_fmt(overheat, 'K')}")
    if distort is not None:
        lines.append(f"{_t('Max Distortion')}: {_fmt(distort)}")
    return "\\n".join(lines)


def enhancements_quantum_drive(root: ET.Element) -> str:
    qd = _find(root, "SCItemQuantumDriveParams")
    if qd is None:
        return ""
    fuel_req = qd.get("quantumFuelRequirement")

    # SQuantumDriveParams used to be an inline struct with a __type marker:
    # <params __type="SQuantumDriveParams" driveSpeed=... />. The 4.x quantum
    # rework dropped the __type attribute, leaving a bare <params> child on
    # SCItemQuantumDriveParams (alongside <splineJumpParams>), which made the
    # type-based lookup miss and silently dropped QT Speed / Spool / Cooldown /
    # Accel / Calibration from every quantum drive. Try the typed form first
    # for older data, then the bare child.
    params   = _find_by_type(root, "SQuantumDriveParams")
    if params is None and qd is not None:
        params = qd.find("params")
    speed    = params.get("driveSpeed")           if params is not None else None
    spool    = params.get("spoolUpTime")          if params is not None else None
    cooldown = params.get("cooldownTime")         if params is not None else None
    cal_rate = params.get("calibrationRate")      if params is not None else None
    cal_min  = params.get("minCalibrationRequirement") if params is not None else None
    cal_max  = params.get("maxCalibrationRequirement") if params is not None else None
    accel1   = params.get("stageOneAccelRate")    if params is not None else None
    accel2   = params.get("stageTwoAccelRate")    if params is not None else None

    pwr      = _find_resource(root, "Power")
    qt_fuel  = _find_resource(root, "QuantumFuel")
    comp_hp  = _attr(root, "SHealthComponentParams", "Health")
    em_sig   = _attr(root, "EMSignature", "nominalSignature")
    ir_sig   = _attr(root, "IRSignature", "nominalSignature")
    overheat = _attr(root, "itemResourceParams", "overheatTemperature")
    distort  = _attr(root, "SDistortionParams", "Maximum")

    lines = []
    if speed is not None:
        speed_mm = float(speed) / 1_000_000
        # Tenths, as Cooldown below: spool times are 4.4, 4.8, 5.3, 8.5... and
        # whole seconds showed 4.8 and 5.3 both as "5s" (#485).
        spool_str = _fmt(spool, "s", 1) if spool else "?"
        lines.append(f"{_t('QT Speed')}: {speed_mm:,.0f} Mm/s  |  {_t('Spool')}: {spool_str}")
    if cooldown is not None:
        lines.append(f"{_t('Cooldown')}: {_fmt(cooldown, 's', 1)}")
    if fuel_req is not None:
        lines.append(f"{_t('Fuel/Gm')}: {float(fuel_req):.4f}")
    if qt_fuel is not None:
        lines.append(f"{_t('QT Fuel Use')}: {_fmt(qt_fuel)} μ/s")
    if accel1 is not None or accel2 is not None:
        parts = []
        if accel1: parts.append(f"S1: {_fmt(accel1)}")
        if accel2: parts.append(f"S2: {_fmt(accel2)}")
        lines.append("Accel:  " + "  |  ".join(parts))
    if cal_rate is not None:
        lines.append(f"{_t('Cal Rate')}: {_fmt(cal_rate)}  |  {_t('Required')}: {_fmt(cal_min)}–{_fmt(cal_max)}")
    if pwr is not None:
        lines.append(f"{_t('Power Draw')}: {_fmt(pwr, ' PU/s')}")
    if comp_hp is not None:
        lines.append(f"{_t('Component HP')}: {_fmt(comp_hp)}")
    if em_sig is not None or ir_sig is not None:
        parts = []
        if em_sig is not None: parts.append(f"{_t('EM')}: {_fmt(em_sig)}")
        if ir_sig is not None: parts.append(f"{_t('IR')}: {_fmt(ir_sig)}")
        lines.append("Signatures:  " + "  |  ".join(parts))
    if overheat is not None:
        try:
            if float(overheat) < _OVERHEAT_PLACEHOLDER:
                lines.append(f"{_t('Overheat Temp')}: {_fmt(overheat, 'K')}")
        except (ValueError, TypeError):
            lines.append(f"{_t('Overheat Temp')}: {_fmt(overheat, 'K')}")
    if distort is not None:
        lines.append(f"{_t('Max Distortion')}: {_fmt(distort)}")
    return "\\n".join(lines)


def enhancements_mining_laser(root: ET.Element) -> str:
    """Extract stats for ship-mounted mining laser entities.

    Covers Arbor, Lancet, Helix, Hofstede, Klein, Impact (under
    ``ships/weapons/mining_laser_*.xml``). CIG's stock descriptions
    already author the headline numbers (Mining Laser Power, Optimal /
    Maximum Range, Module Slots, Resistance / Instability modifiers),
    so this function focuses on stats that DON'T appear in the
    description today: component HP, damage resistances, fire-beam
    energy draw + heat + wear, distortion threshold, and the per-mode
    damage-per-second values from the fire actions.

    The mining-laser modifier block (``SEntityComponentMiningLaserParams``)
    holds the laserInstability / chargeWindow / resistance / filter
    modifier values. Those duplicate what CIG already prints, but the
    user-confirmed convention for this gear category is "append always
    — CIG sometimes forgets to update the description after a balance
    pass", so they're emitted here too.

    Mining lasers that reference a globalParams record by UUID for
    their BASE values (mining-laser power range, optimal range, etc.)
    don't have those base values resolved here in v1 — local extraction
    only. That's a v2 enhancement; for now CIG's description is the
    source of truth for the base values and this function adds the
    overlay-style stats the user can't see elsewhere.
    """
    lines: list[str] = []

    # Per-fire-action damage-per-second + beam ranges + energy draw + heat.
    # Mining lasers have two fire actions in their <fireActions> wrapper:
    # the fracture beam (mining damage type) and the extraction beam.
    # Each carries its own DamageEnergy, full/zero range, and energy curve.
    fire_actions = root.findall(".//fireActions/SWeaponActionFireBeamParams")
    if not fire_actions:
        fire_actions = root.findall(".//SWeaponActionFireBeamParams")
    for idx, fa in enumerate(fire_actions, 1):
        # Mode label from mannequinTag (laser/tractor) → human label.
        mannequin = fa.find("mannequinTag")
        mtag = mannequin.get("tag") if mannequin is not None else ""
        mode = {"laser": _t("Fracture"), "tractor": _t("Extraction")}.get(mtag) or f"{_t('Beam')} {idx}"

        dps_el = fa.find("damagePerSecond/DamageInfo")
        dps = dps_el.get("DamageEnergy") if dps_el is not None else None
        full_r = fa.get("fullDamageRange")
        zero_r = fa.get("zeroDamageRange")
        e_min  = fa.get("minEnergyDraw")
        e_max  = fa.get("maxEnergyDraw")
        heat_s = fa.get("heatPerSecond")
        wear_s = fa.get("wearPerSecond")

        # Only emit a line if at least one numeric is non-zero; templates
        # ship with zeroed defaults that aren't worth showing.
        nonzero = any(
            v not in (None, "", "0", "0.0") for v in (dps, full_r, zero_r, e_min, e_max, heat_s, wear_s)
        )
        if not nonzero:
            continue
        parts: list[str] = []
        if dps not in (None, "0", "0.0"):
            parts.append(f"{_t('DPS')}: {_fmt(dps)}")
        if full_r not in (None, "0", "0.0") or zero_r not in (None, "0", "0.0"):
            # En dash, not the arrow "→" this used to use — the in-game
            # Vehicle Loadout Manager's item-description font has no glyph
            # for it and renders a fallback box character instead (reported
            # on GitHub). The en dash is already used for Energy just below
            # and reads fine there, so it's a safe, tested-working choice.
            parts.append(f"{_t('Range')}: {_fmt(full_r, 'm')}–{_fmt(zero_r, 'm')}")
        if e_max not in (None, "0", "0.0"):
            if e_min and e_min != e_max and e_min not in ("0", "0.0"):
                parts.append(f"{_t('Energy')}: {_fmt(e_min)}–{_fmt(e_max)} PU/s")
            else:
                parts.append(f"{_t('Energy')}: {_fmt(e_max)} PU/s")
        if heat_s not in (None, "0", "0.0"):
            parts.append(f"{_t('Heat')}: {_fmt(heat_s)}/s")
        if wear_s not in (None, "0", "0.0"):
            parts.append(f"{_t('Wear')}: {wear_s}/s")
        if parts:
            # Plain label, not <EM4>-wrapped — matches every other component
            # extractor (enhancements_shield etc.) and avoids the Vehicle
            # Loadout Manager's item-description widget showing the raw tag
            # text literally (that widget doesn't interpret EM4 rich-text,
            # unlike mission descriptions elsewhere; reported on GitHub).
            lines.append(f"{mode}:  " + "  |  ".join(parts))

    # Mining-laser modifier overlay. CIG's description has these but the
    # user wants them re-emitted from XML so balance updates surface even
    # when the description text rots.
    mlp = _find(root, "SEntityComponentMiningLaserParams")
    if mlp is not None:
        modifiers = mlp.find("miningLaserModifiers")
        if modifiers is not None:
            mod_parts: list[str] = []
            for child_tag, label in (
                ("laserInstability",                "Instability"),
                ("optimalChargeWindowSizeModifier","Optimal Charge Window"),
                ("resistanceModifier",             "Resistance"),
            ):
                fm = modifiers.find(f"{child_tag}/FloatModifierMultiplicative")
                if fm is not None:
                    val = fm.get("value")
                    if val and val not in ("0", "0.0"):
                        sign = "+" if float(val) > 0 else ""
                        mod_parts.append(f"{label}: {sign}{val}%")
            filter_fm = mlp.find("filterParams/filterModifier/FloatModifierMultiplicative")
            if filter_fm is not None:
                fval = filter_fm.get("value")
                if fval and fval not in ("0", "0.0"):
                    sign = "+" if float(fval) > 0 else ""
                    mod_parts.append(f"{_t('Inert Filter')}: {sign}{fval}%")
            if mod_parts:
                lines.append("Modifiers:  " + "  |  ".join(mod_parts))

    # Structural stats — component HP + distortion + ship-component-style
    # signatures if they happen to be present on a ship-mountable laser.
    comp_hp = _attr(root, "SHealthComponentParams", "Health")
    if comp_hp is not None:
        lines.append(f"{_t('Component HP')}: {_fmt(comp_hp)}")
    distort = _attr(root, "SDistortionParams", "Maximum")
    if distort is not None and distort not in ("0", "0.0"):
        lines.append(f"{_t('Max Distortion')}: {_fmt(distort)}")
    em_sig = _attr(root, "EMSignature", "nominalSignature")
    ir_sig = _attr(root, "IRSignature", "nominalSignature")
    if em_sig is not None or ir_sig is not None:
        sig_parts: list[str] = []
        if em_sig is not None and em_sig not in ("0", "0.0"):
            sig_parts.append(f"{_t('EM')}: {_fmt(em_sig)}")
        if ir_sig is not None and ir_sig not in ("0", "0.0"):
            sig_parts.append(f"{_t('IR')}: {_fmt(ir_sig)}")
        if sig_parts:
            lines.append("Signatures:  " + "  |  ".join(sig_parts))

    return "\\n".join(lines) if lines else ""


def enhancements_salvage_tool(root: ET.Element) -> str:
    """Extract stats for handheld salvage tools.

    Covers the Renovar XTR (``weapons/fps_weapons/grin_salvage_repair_01.xml``)
    and the multitool's salvage_repair mode
    (``weapons/fps_weapons/grin_multitool_01_default_salvage_repair.xml``).
    Both expose a pair of ``SWeaponActionFireSalvageRepairParams`` —
    one for Repair mode, one for Salvage mode — each carrying its own
    repair-rate / efficiency / ramp-up curve. Renders both modes side
    by side so a player can compare a single tool's two halves without
    leaving the description.

    Skipped: ship-mounted salvage equipment under ``ships/salvagemunching``
    is currently placeholder XMLs with ``Name="@LOC_PLACEHOLDER"`` — no
    real stats to extract until CIG fleshes those records out.
    """
    lines: list[str] = []

    fire_actions = root.findall(".//SWeaponActionFireSalvageRepairParams")
    for fa in fire_actions:
        # Mode is encoded on the element itself via the `salvageRepairMode`
        # attribute ("Repair" / "Salvage"). Use it as the plain-text header.
        mode = fa.get("salvageRepairMode") or fa.get("name") or "Mode"
        eff      = fa.get("materialEfficiency")
        hp_rate  = fa.get("maxHealthRepairRate")
        dmg_rate = fa.get("maxDamageMapRepairRate")
        h2a      = fa.get("healthToAmmoRatio")
        ramp_up  = fa.get("rampUpTime")
        ramp_dn  = fa.get("rampDownTime")
        e_min    = fa.get("minEnergyDraw")
        e_max    = fa.get("maxEnergyDraw")
        heat_s   = fa.get("heatPerSecond")
        wear_s   = fa.get("wearPerSecond")

        parts: list[str] = []
        if hp_rate not in (None, "0", "0.0"):
            parts.append(f"{_t('HP Rate')}: {_fmt(hp_rate)}/s")
        if dmg_rate not in (None, "0", "0.0"):
            parts.append(f"{_t('Damage-Map Rate')}: {_fmt(dmg_rate)}/s")
        if eff not in (None, "1", "1.0"):
            # 1.0 is the default no-op — only emit when CIG actually tunes
            # below unity (Renovar Salvage mode runs at 0.7 efficiency).
            parts.append(f"{_t('Material Efficiency')}: {_fmt(eff, '', 2)}")
        if h2a not in (None, "0", "0.0"):
            parts.append(f"{_t('HP/Ammo')}: {_fmt(h2a, '', 2)}")
        if ramp_up not in (None, "0", "0.0") or ramp_dn not in (None, "0", "0.0"):
            # Plain "up"/"down" words, not the "↑"/"↓" arrows this used to
            # use — same missing-glyph issue as the mining-laser Range line
            # (see the note there): the in-game item-description font has
            # no glyph for them and shows a fallback box character instead.
            parts.append(f"{_t('Ramp')}: {_fmt(ramp_up, 's', 1)} {_t('up')}, {_fmt(ramp_dn, 's', 1)} {_t('down')}")
        if e_max not in (None, "0", "0.0"):
            if e_min and e_min != e_max and e_min not in ("0", "0.0"):
                parts.append(f"{_t('Energy')}: {_fmt(e_min)}–{_fmt(e_max)} PU/s")
            else:
                parts.append(f"{_t('Energy')}: {_fmt(e_max)} PU/s")
        if heat_s not in (None, "0", "0.0"):
            parts.append(f"{_t('Heat')}: {_fmt(heat_s)}/s")
        if wear_s not in (None, "0", "0.0"):
            parts.append(f"{_t('Wear')}: {wear_s}/s")
        if parts:
            # Plain label — see the matching note in enhancements_mining_laser.
            lines.append(f"{mode}:  " + "  |  ".join(parts))

    # Structural stats (durability / wear) — same pattern as mining lasers.
    comp_hp = _attr(root, "SHealthComponentParams", "Health")
    if comp_hp is not None and comp_hp not in ("0", "0.0"):
        lines.append(f"{_t('Component HP')}: {_fmt(comp_hp)}")
    wear_max = _attr(root, "SWearAccumulatorParams", "MaxLifetimeHours")
    if wear_max is not None and wear_max not in ("0", "0.0"):
        lines.append(f"{_t('Max Lifetime')}: {_fmt(wear_max, 'h', 1)}")

    return "\\n".join(lines) if lines else ""


def _extract_mission_xp(root: ET.Element, reputation_lookup: dict[str, int] | None = None) -> int:
    """Extract mission success XP from primary reputation scope only.

    Gets the first (success outcome) reputation rewards, but only sums from the PRIMARY faction.
    Ignores bonus reputation for secondary factions/scopes. This matches SCMDB mission XP values
    which show only the primary faction reward, not bonuses.
    """
    reputation_lookup = reputation_lookup or {}
    total_rep_xp = 0

    # Only process the first SReputationAmountListParams (the success outcome)
    rep_lists = root.findall(".//missionResultReputationRewards/SReputationAmountListParams")
    if rep_lists:
        first_outcome = rep_lists[0]
        rep_amounts = first_outcome.findall(".//SReputationAmountParams")

        # Only count the FIRST reputation scope (primary faction)
        # Skip bonus reputation for secondary factions/scopes
        if rep_amounts:
            primary_scope = rep_amounts[0].get("reputationScope")
            for rep_amount in rep_amounts:
                # Only count rewards from the primary reputation scope
                if rep_amount.get("reputationScope") == primary_scope:
                    reward_uuid = rep_amount.get("reward")
                    if reward_uuid and reward_uuid in reputation_lookup:
                        xp_val = reputation_lookup[reward_uuid]
                        total_rep_xp += xp_val

    return total_rep_xp


# Spawn-group classification buckets surfaced in the MISSION DETAILS block.
# The four-bucket model replaces the pre-1.4.1 binary "Enemies / Non-hostiles"
# tally that defaulted any unrecognized spawn-group name to hostile, silently
# miscounting civilians, recipients, and inanimate satellites as enemies.
SPAWN_HOSTILE = "hostile"
SPAWN_FRIENDLY = "friendly"
SPAWN_OBJECTIVE = "objective"
SPAWN_UNKNOWN = "unknown"

# Keyword table grounded in a full sweep of the LIVE DataForge cache
# (3,123 mission + contract XMLs, 86 distinct ship-group names + 368 NPC-group
# names). Earlier entries win — order is "specific compound names → objective
# patterns → specific NPC roles → civilians → faction names → generic hostile
# signals → wave/tier rollup → generic friendly catch-all". The kind column is
# "ship", "npc", or None (matches either). Substring match against name.lower().
#
# Notable calls locked here:
#   * "Allies" → hostile. In mercenary/council contracts the player IS the
#     attacker; the "Allies" group spawned under AlliedSpawnDescriptions_BP is
#     reinforcements allied with the antagonist NPC, not the player.
#   * "Defenders" → hostile in both kinds. Mercenary bounty-kill contracts
#     spawn them under MissionTargets_BP alongside the Target group — they
#     defend the bounty target. Pre-1.4.1, the bare "defend" substring routed
#     ship-context Defenders to friendly (wrong).
#   * "Civs" / "Civ" → friendly. Pre-1.4.1, only the literal "civilian"
#     substring matched, so the 80+ shorthand occurrences in infiltrate
#     missions defaulted to hostile.
#   * "Reinforcments" (missing 'e') and "Civillian" (extra 'l') are CIG typos
#     in the source data — matched explicitly so they don't fall to Unknown.
#   * Wave / tier / spawn-closet names roll up to a single "Hostiles" or
#     "Hostile Wave" label rather than fragmenting into per-tier sub-counts.
_SPAWN_KEYWORD_TABLE: tuple[tuple[str, str | None, str, str], ...] = (
    # --- Tier 1: highly specific compound names ---
    ("shiptodefend",     "ship", SPAWN_FRIENDLY,  "Ships to Defend"),
    ("ship to defend",   "ship", SPAWN_FRIENDLY,  "Ships to Defend"),
    ("escortship",       "ship", SPAWN_FRIENDLY,  "Escort Wings"),
    ("escort ship",      "ship", SPAWN_FRIENDLY,  "Escort Wings"),
    ("salvageable",      "ship", SPAWN_FRIENDLY,  "Salvageable Ships"),
    ("recipientship",    "ship", SPAWN_FRIENDLY,  "Recipient"),
    ("recipient",        "ship", SPAWN_FRIENDLY,  "Recipient"),
    ("friendlyship",     "ship", SPAWN_FRIENDLY,  "Friendlies"),
    ("interdiction",     "ship", SPAWN_HOSTILE,   "Interdiction Ships"),
    ("acepilotship",     "ship", SPAWN_HOSTILE,   "Ace Pilots"),
    ("acepilot",         "ship", SPAWN_HOSTILE,   "Ace Pilots"),
    ("ace pilot",        "ship", SPAWN_HOSTILE,   "Ace Pilots"),
    ("heist",            "ship", SPAWN_HOSTILE,   "Heist Target"),
    ("security ships",   "ship", SPAWN_HOSTILE,   "Security Forces"),
    ("security_ships",   "ship", SPAWN_HOSTILE,   "Security Forces"),
    # ``initialenemies`` is matched here (above the generic ``enemy`` substring
    # at tier 7) so the wave-style spawn label wins over the generic hostile
    # label — keeps it visually grouped with other waves ("Hostile Wave").
    ("initialenemies",   "ship", SPAWN_HOSTILE,   "Hostile Wave"),

    # --- Tier 2: specific hostile faction / creature names ---
    # These beat the generic NPC role keywords at tier 6 so a compound name
    # like "PrivSec - Sentry - 4" or "Soldier Pirate x 3" labels by faction
    # rather than role (the user explicitly asked for faction-level labels).
    ("pirate",           None,   SPAWN_HOSTILE,   "Pirates"),
    ("bandit",           None,   SPAWN_HOSTILE,   "Bandits"),
    ("xeno",             "ship", SPAWN_HOSTILE,   "Xeno Threat"),
    ("vulture",          "ship", SPAWN_HOSTILE,   "Xeno Threat"),
    ("ninetails",        None,   SPAWN_HOSTILE,   "Nine Tails"),
    ("nine tails",       None,   SPAWN_HOSTILE,   "Nine Tails"),
    ("nine_tails",       None,   SPAWN_HOSTILE,   "Nine Tails"),
    ("mauler",           "ship", SPAWN_HOSTILE,   "Maulers"),
    ("polaris",          "ship", SPAWN_HOSTILE,   "Polaris"),
    ("prospector",       "ship", SPAWN_HOSTILE,   "Prospectors"),
    ("kopion",           None,   SPAWN_HOSTILE,   "Kopions"),
    ("private security", "npc",  SPAWN_HOSTILE,   "Private Security"),
    ("privatesecurity",  "npc",  SPAWN_HOSTILE,   "Private Security"),
    ("privsec",          "npc",  SPAWN_HOSTILE,   "Private Security"),

    # --- Tier 3: civilians + hostages (friendly) ---
    # Placed before Objectives so "Probe Civillian" (CIG typo + civilian
    # context) lands in Friendlies rather than Objectives — civilian intent
    # is stronger than the inanimate-probe signal.
    ("civilian",         None,   SPAWN_FRIENDLY,  "Civilians"),
    ("civillian",        None,   SPAWN_FRIENDLY,  "Civilians"),  # CIG typo
    ("civs",             "npc",  SPAWN_FRIENDLY,  "Civilians"),
    ("civ",              "npc",  SPAWN_FRIENDLY,  "Civilians"),
    ("hostage",          "npc",  SPAWN_FRIENDLY,  "Hostages"),

    # --- Tier 4: inanimate / McGuffin objectives ---
    ("probe ",           "ship", SPAWN_OBJECTIVE, "Probe"),
    ("probe1",           "ship", SPAWN_OBJECTIVE, "Probe"),
    ("probe2",           "ship", SPAWN_OBJECTIVE, "Probe"),
    ("probe3",           "ship", SPAWN_OBJECTIVE, "Probe"),

    # --- Tier 5: Allies → hostile (ambush / mercenary context) ---
    ("allies",           "ship", SPAWN_HOSTILE,   "Hostile Allies"),
    ("ally",             "ship", SPAWN_HOSTILE,   "Hostile Allies"),

    # --- Tier 6: specific NPC roles ---
    ("boss",             "npc",  SPAWN_HOSTILE,   "Boss"),
    ("backup",           "npc",  SPAWN_HOSTILE,   "Backup"),
    ("juggernaut",       None,   SPAWN_HOSTILE,   "Juggernauts"),
    ("sniper",           "npc",  SPAWN_HOSTILE,   "Snipers"),
    ("cqc",              "npc",  SPAWN_HOSTILE,   "CQC"),
    ("soldier",          "npc",  SPAWN_HOSTILE,   "Soldiers"),
    ("techie",           "npc",  SPAWN_HOSTILE,   "Technicians"),
    ("techi",            "npc",  SPAWN_HOSTILE,   "Technicians"),
    ("tech",             "npc",  SPAWN_HOSTILE,   "Technicians"),
    ("captain",          "npc",  SPAWN_HOSTILE,   "Captain"),
    ("sentry",           "npc",  SPAWN_HOSTILE,   "Sentries"),
    ("guard",            "npc",  SPAWN_HOSTILE,   "Guards"),
    ("grunt",            "npc",  SPAWN_HOSTILE,   "Grunts"),
    ("attacker",         "npc",  SPAWN_HOSTILE,   "Attackers"),

    # --- Tier 7: generic hostile signal words ---
    ("target",           None,   SPAWN_HOSTILE,   "Targets"),
    ("reinforcement",    None,   SPAWN_HOSTILE,   "Reinforcements"),
    ("reinforcments",    None,   SPAWN_HOSTILE,   "Reinforcements"),  # CIG typo
    ("enemy",            None,   SPAWN_HOSTILE,   "Hostiles"),
    ("enemies",          None,   SPAWN_HOSTILE,   "Hostiles"),
    ("hostile",          None,   SPAWN_HOSTILE,   "Hostiles"),
    # Defenders OF the player's target (bounty kill, infiltrate) = hostile.
    ("defender",         None,   SPAWN_HOSTILE,   "Defenders"),

    # --- Tier 8: wave / tier / generic-hostile rollup ---
    ("wave",             "ship", SPAWN_HOSTILE,   "Hostile Wave"),
    # NPC tier / difficulty / location-coded spawns collapse to a single
    # "Hostiles" label so the breakdown doesn't fragment into Level-1-x3,
    # Level-2-x3, ... for every dataheist tier.
    ("level ",           "npc",  SPAWN_HOSTILE,   "Hostiles"),
    ("lightspawn",       "npc",  SPAWN_HOSTILE,   "Hostiles"),
    ("mediumspawn",      "npc",  SPAWN_HOSTILE,   "Hostiles"),
    ("heavyspawn",       "npc",  SPAWN_HOSTILE,   "Hostiles"),
    ("basic",            "npc",  SPAWN_HOSTILE,   "Hostiles"),
    ("easy",             "npc",  SPAWN_HOSTILE,   "Hostiles"),
    ("medium",           "npc",  SPAWN_HOSTILE,   "Hostiles"),
    ("hard",             "npc",  SPAWN_HOSTILE,   "Hostiles"),
    ("exterior",         "npc",  SPAWN_HOSTILE,   "Hostiles"),
    ("defence",          "npc",  SPAWN_HOSTILE,   "Hostiles"),
    ("building",         "npc",  SPAWN_HOSTILE,   "Hostiles"),
    ("spawncloset",      "npc",  SPAWN_HOSTILE,   "Hostiles"),

    # --- Tier 9: generic friendly catch-all (lowest priority) ---
    ("escort",           None,   SPAWN_FRIENDLY,  "Escorts"),
    ("friendly",         None,   SPAWN_FRIENDLY,  "Friendlies"),
    ("protect",          None,   SPAWN_FRIENDLY,  "Protected"),
)


def classify_spawn_group(name: str, kind: str) -> tuple[str, str]:
    """Return ``(bucket, display_label)`` for a spawn-group ``Name``.

    ``kind`` is ``"ship"`` or ``"npc"``. Falls through to
    ``(SPAWN_UNKNOWN, "Unknown")`` when no keyword matches — the new "Unknown"
    bucket replaces the pre-1.4.1 default-to-hostile behavior that silently
    miscounted any unrecognized name as an enemy. Callers that have the
    enclosing XML element handy can pass it to ``_wrapper_hostile_fallback``
    to recover a hostile classification when the Name itself is empty or
    unmatched but the parent ``MissionProperty`` wrapper is player-relative.
    """
    name_lower = name.lower()
    for substring, kind_filter, bucket, label in _SPAWN_KEYWORD_TABLE:
        if kind_filter is not None and kind_filter != kind:
            continue
        if substring in name_lower:
            return bucket, label
    return SPAWN_UNKNOWN, "Unknown"


# Player-relative MissionProperty wrappers that reliably indicate hostile-to-
# player intent regardless of mission template. Used as a fallback ONLY when
# Name-keyword classification returns Unknown — most commonly when CIG omits
# the spawn-group ``Name`` attribute entirely (e.g. 27 unnamed groups in the
# eckhart ship-ambush XML, all wrapped in ``TargetSpawnDescriptions_BP``).
#
# The relational wrappers — ``AlliedSpawnDescriptions_BP``,
# ``AttackedShipSpawnDescriptions_BP``, ``ReinforcementsSpawnDescriptions_BP``
# — are deliberately NOT in this list because their hostility flips per
# mission template (e.g. "Allies" of the antagonist NPC in an ambush mission
# are hostile to the player; reinforcements in a defend mission are friendly).
# Only wrappers whose semantics are stable from the player's perspective
# qualify: Hostile (literal), Target (player-relative — players target
# hostiles), Boss (always hostile), Eliminate (verb is unambiguous).
#
# Format: (lowercase_substring_match_against_missionVariableName, display_label).
# Earlier entries win.
_WRAPPER_HOSTILE_FALLBACK: tuple[tuple[str, str], ...] = (
    ("hostileshipspawn",   "Hostiles"),
    ("hostilespawn",       "Hostiles"),
    ("targetspawn",        "Targets"),
    ("eliminate",          "Hostiles"),
    ("boss",               "Boss"),
)


def _wrapper_hostile_fallback(group: ET.Element) -> tuple[str, str] | None:
    """Return ``(SPAWN_HOSTILE, label)`` if ``group`` sits inside a
    player-relative hostile ``MissionProperty`` wrapper, else ``None``.

    Walks up the XML tree via ``getparent()`` to find the nearest enclosing
    ``<MissionProperty missionVariableName="...">``; only the first one is
    inspected. When the wrapper name matches a substring in
    ``_WRAPPER_HOSTILE_FALLBACK``, the spawn group is reclassified as hostile
    with the wrapper-derived label; otherwise the lookup stops there (the
    wrapper IS the local mission context, walking further up doesn't help).
    """
    node = group.getparent()
    while node is not None:
        if node.tag == "MissionProperty":
            wrapper_name = (node.get("missionVariableName") or "").lower()
            for substring, label in _WRAPPER_HOSTILE_FALLBACK:
                if substring in wrapper_name:
                    return SPAWN_HOSTILE, label
            return None
        node = node.getparent()
    return None


# Per-bucket per-label breakdown of spawn counts. Outer key: bucket constant
# (SPAWN_HOSTILE / SPAWN_FRIENDLY / SPAWN_OBJECTIVE / SPAWN_UNKNOWN). Inner
# key: display label produced by ``classify_spawn_group``. Value: count.
SpawnBreakdown = dict[str, dict[str, int]]


def _empty_spawn_breakdown() -> SpawnBreakdown:
    return {
        SPAWN_HOSTILE: {},
        SPAWN_FRIENDLY: {},
        SPAWN_OBJECTIVE: {},
        SPAWN_UNKNOWN: {},
    }


def _add_spawn(breakdown: SpawnBreakdown, bucket: str, label: str, count) -> None:
    """Add *count* (a number, or ``(fewest, most)``, see _span) to a label."""
    low, high = _span(count)
    if high <= 0:
        return
    old_low, old_high = _span(breakdown[bucket].get(label, 0))
    breakdown[bucket][label] = _span_value(old_low + low, old_high + high)


def _within_excluded_subtree(node: ET.Element, scope: ET.Element,
                             exclude_tags: str | tuple[str, ...] | None) -> bool:
    """True if ``node`` has an ancestor tagged one of ``exclude_tags`` at or
    below ``scope`` (exclusive of ``scope`` itself). Walks up via
    ``getparent()``. Accepts a single tag name or a tuple of names.

    Used to keep handler-scope spawn extraction from reaching down into the
    handler's child mission variants — see ``_extract_spawn_counts``'s
    ``exclude_within`` and issue #186.
    """
    if not exclude_tags:
        return False
    tags = (exclude_tags,) if isinstance(exclude_tags, str) else exclude_tags
    parent = node.getparent()
    while parent is not None and parent is not scope:
        if parent.tag in tags:
            return True
        parent = parent.getparent()
    return False


def _spawn_count(value: str, group: str, attribute: str) -> int:
    """*value* as a whole number, also when it is written as "4.0". Anything else
    counts as 0 with a WARNING, so a mission loses that spawn line and keeps its
    variant: over half of LIVE's contracts read a count, and one change to how counts
    are written would otherwise fail every generation (see ContractScanFailed).
    """
    try:
        return int(value)
    except ValueError:
        pass
    try:
        if float(value).is_integer():
            return int(float(value))
    except ValueError:
        pass
    logger.warning(
        f"Spawn count is not a whole number, counted as 0: {group} {attribute}={value!r}"
    )
    return 0


# ── What a contract runs with: its merged mission properties ─────────────────
# A contract's mission properties come from three places, each replacing an
# earlier one with the same missionVariableName: its template's
# contractProperties (found by the contract's ``template`` GUID), its
# handler's contractParams/propertyOverrides, then its own
# paramOverrides/propertyOverrides. Every spawn group on LIVE sits in one of
# them (Nov 2026), and 174 released contracts have template ship groups they
# do not override, most of them template aces, which reading the contract
# alone missed.


def _merged_properties(template_props: "ET.Element | None", handler: "ET.Element | None",
                       contract: "ET.Element | None") -> list:
    """The ``MissionProperty`` elements a contract runs with, each name once:
    the template's (*template_props*, its ``contractProperties``), then the
    handler's, then the contract's own, a later one taking an earlier one's
    place. Properties with no name, and two of one name in the same place,
    are all kept."""
    sources = (
        (template_props, "./MissionProperty"),
        (handler, "./contractParams/propertyOverrides/MissionProperty"),
        (contract, "./paramOverrides/propertyOverrides/MissionProperty"),
    )
    merged: dict = {}
    for element, path in sources:
        if element is None:
            continue
        own: dict = {}
        for prop in element.findall(path):
            own.setdefault(prop.get("missionVariableName") or id(prop), []).append(prop)
        merged.update(own)
    return [prop for props in merged.values() for prop in props]


# The properties that decide whether a spawn property's groups come at all,
# by the end of their name: a chance (the weighted mean of its float
# options, out of *scale*) or a switch (a boolean). A prefix before that end
# carries over to the spawn properties: AllEncounters_AcePilotChance_BP
# decides AllEncounters_AcePilot_BP, DropoffLocation2_PercentageChanceOf
# Encounter_BP decides DropoffLocation2_ShipsToSpawn_BP. LIVE's other
# chances (AmbushChance_BP, InvisibleTimer_ReinforcementChance_BP, ...) name
# no spawn property they could stand for, so they are left alone.
_SPAWN_CHANCE_RULES: tuple[tuple[str, tuple[str, ...], float], ...] = (
    ("AcePilotChance_BP", ("AcePilot_BP",), 1.0),
    ("EnableAlliedReinforcements_BP", ("AlliedSpawnDescriptions_BP",), 1.0),
    ("ReinforcementsSpawnChance_BP", ("ReinforcementsSpawnDescription_BP",), 1.0),
    ("EscortReinforcementChance_BP", ("EscortReinforcementsWave01_BP",
                                      "EscortReinforcementsWave02_BP",
                                      "EscortReinforcementsWave03_BP"), 1.0),
    ("InterdictionChance_BP", ("InterdictionShips_BP",), 1.0),
    ("ChanceOfReinforcements_BP", ("Reinforcements_BP",), 1.0),
    ("PercentageChanceOfEncounter_BP", ("ShipsToSpawn_BP",), 100.0),
)


def _property_value(prop: ET.Element) -> "float | None":
    """A switch property as 1 or 0, or a chance property's weighted mean;
    None when it holds neither."""
    switch = prop.find(".//MissionPropertyValue_Boolean")
    if switch is not None:
        return 1.0 if switch.get("value") == "1" else 0.0
    total = weights = 0.0
    for option in prop.findall(".//MissionPropertyValueOption_Float"):
        try:
            value = float(option.get("value", ""))
            weight = float(option.get("weighting", "1"))
        except ValueError:
            continue
        if weight > 0 and value == value and abs(value) != float("inf"):
            total += value * weight
            weights += weight
    return total / weights if weights else None


def _spawn_chances(props) -> dict[str, float]:
    """Each spawn property's chance of coming, from 0 to 1, for the spawn
    properties a chance or switch among *props* decides
    (_SPAWN_CHANCE_RULES); one not named here comes for certain."""
    chances: dict[str, float] = {}
    for prop in props:
        name = prop.get("missionVariableName") or ""
        for ending, targets, scale in _SPAWN_CHANCE_RULES:
            prefix = name[: -len(ending)]
            if not name.endswith(ending) or (prefix and not prefix.endswith("_")):
                continue
            value = _property_value(prop)
            if value is not None:
                for target in targets:
                    chances[prefix + target] = min(max(value / scale, 0.0), 1.0)
            break
    return chances


def _group_chance(group: ET.Element, chances: "dict[str, float] | None") -> float:
    """The chance a spawn group comes: its property's, 1 when none decides it."""
    if not chances:
        return 1.0
    node = group.getparent()
    while node is not None:
        if node.tag == "MissionProperty":
            return chances.get(node.get("missionVariableName") or "", 1.0)
        node = node.getparent()
    return 1.0


def _chance_text(chance: float) -> str:
    """``10%``, or ``<1%`` for a chance that rounds to nothing."""
    percent = round(chance * 100)
    return f"{percent}%" if percent >= 1 else "<1%"


def _has_spawn_group(element: ET.Element) -> bool:
    """Whether a ship or on-foot spawn group sits anywhere in *element*."""
    groups = element.iter("SpawnDescription_ShipGroup", "SpawnDescription_NPC_Group")
    return next(groups, None) is not None


def _contract_spawn_scopes(props: list, contract: ET.Element) -> tuple[list, bool]:
    """Where a contract's spawn groups are, as ``(element, exclude_within)``
    scopes: each of its merged properties (_merged_properties) that has one,
    then its spawn groups that sit in no property (none on LIVE, Nov 2026;
    kept for a file that places them so). The flag says whether the contract
    has a spawn group of its own at all; one without inherits its handler's
    groups that sit in no property."""
    own = _has_spawn_group(contract)
    scopes: list = [(prop, None) for prop in props if _has_spawn_group(prop)]
    if own:
        scopes.append((contract, ("MissionProperty",)))
    return scopes, own


def _groups_in(element, exclude_within, tag: str):
    """The *tag* spawn groups in *element* outside *exclude_within*, or in each
    ``(element, exclude_within)`` scope when *element* is a list of them."""
    scopes = element if isinstance(element, list) else [(element, exclude_within)]
    for scope, exclude in scopes:
        for group in scope.findall(f".//{tag}"):
            if not _within_excluded_subtree(group, scope, exclude):
                yield group


def _slot_options(group: ET.Element) -> list[list[ET.Element]]:
    """A ship group's slots, each the ``SpawnDescription_Ship`` options the
    game picks one of; every slot spawns. A group with no
    ``SpawnDescription_ShipOptions`` has one slot per ship."""
    slot_elements = group.findall(".//SpawnDescription_ShipOptions")
    if slot_elements:
        return [s.findall("./options/SpawnDescription_Ship") for s in slot_elements]
    return [[s] for s in group.findall(".//SpawnDescription_Ship")]


def _ship_group_span(group: ET.Element, name: str) -> tuple[int, int]:
    """The fewest and most ships a group spawns: one option per slot, the
    smallest and the biggest."""
    low = high = 0
    for options in _slot_options(group):
        amounts = [max(_spawn_count(s.get("concurrentAmount", "0"), name, "concurrentAmount"), 0)
                   for s in options]
        if amounts:
            low += min(amounts)
            high += max(amounts)
    return low, high


# A spawn count in a SpawnBreakdown is a number, or (fewest, most) when the
# game picks among options of different sizes.
def _span(count) -> tuple[int, int]:
    return count if isinstance(count, tuple) else (count, count)


def _span_value(low: int, high: int):
    return low if low == high else (low, high)


def _span_text(count) -> str:
    low, high = _span(count)
    return f"{low}" if low == high else f"{low}-{high}"


def _extract_spawn_counts(element,
                          exclude_within: str | tuple[str, ...] | None = None,
                          chances: "dict[str, float] | None" = None,
                          label_chances: "dict[str, float] | None" = None) -> SpawnBreakdown:
    """Extract a per-bucket per-label breakdown of spawn descriptions.

    Parses ``SpawnDescription_ShipGroup`` and ``SpawnDescription_NPC_Group``
    elements within the given XML element scope, classifies each by name via
    :func:`classify_spawn_group`, and aggregates counts per (bucket, label).

    ``exclude_within`` skips any spawn group nested inside a descendant tagged
    with one of the given names. The handler-level fallback passes
    ``("CareerContract", "Contract")`` so a contract with no spawns of its own
    inherits only spawns defined directly at handler scope (the genuine shared
    default), NOT the union of every sibling contract's roster — which leaked
    e.g. ground "Kopions"/"Soldiers" onto an easy 9-probe satellite mission
    (#186). ``Contract`` (not just ``CareerContract``) must be excluded too:
    a handler's ``introContracts`` wraps its one-time intro mission in a
    ``<Contract>`` tag (the same tag List-type handlers use for their regular
    children), and without excluding it, the intro mission's own roster
    (e.g. Foxwell Enforcement's "Attackers"/"Defenders" FPS NPCs, scoped to
    just its one-time "Mercenary Intro" contract) leaked into every sibling
    CareerContract with no spawns of its own — including the unrelated
    "Destroy Data Skimmers"/"Handle Security Threat" satellite-probe missions,
    which have no combat roster and shouldn't show any Hostiles at all.

    Pre-1.4.1 this returned ``(num_waves, num_enemies, num_not_enemies)`` and
    bucketed everything unrecognized as hostile — see the keyword-table
    docstring for the misclassifications that surfaced.

    *element* may also be a list of ``(element, exclude_within)`` scopes
    (_contract_spawn_scopes). A ship group counts one option per slot, the
    game picking one, so a slot of 3 or 4 scouts is ``(3, 4)`` (see _span);
    adding every option up read a slot of choices as all of them. *chances*
    (_spawn_chances) leaves out a group whose chance is 0, and
    *label_chances* gets each label's highest chance of the groups counted.
    """
    breakdown = _empty_spawn_breakdown()

    for sg in _groups_in(element, exclude_within, "SpawnDescription_ShipGroup"):
        chance = _group_chance(sg, chances)
        if chance <= 0:
            continue
        name = sg.get("Name", "")
        low, high = _ship_group_span(sg, name)
        if high <= 0:
            continue
        # Turret ship-groups are reported separately by _extract_turret_info;
        # skipping them here keeps them off the Hostiles tally so the
        # MISSION DETAILS block doesn't double-count once as Hostiles and
        # once as Turrets.
        if "turret" in name.lower():
            continue
        bucket, label = _group_bucket(sg, name, "ship")
        _add_spawn(breakdown, bucket, label, _span_value(low, high))
        if label_chances is not None:
            label_chances[label] = max(label_chances.get(label, 0.0), chance)

    for ng in _groups_in(element, exclude_within, "SpawnDescription_NPC_Group"):
        chance = _group_chance(ng, chances)
        if chance <= 0:
            continue
        name = ng.get("Name", "")
        total_npcs = _npc_group_total(ng, name)
        if total_npcs <= 0:
            continue
        bucket, label = _group_bucket(ng, name, "npc")
        _add_spawn(breakdown, bucket, label, total_npcs)
        if label_chances is not None:
            label_chances[label] = max(label_chances.get(label, 0.0), chance)

    return breakdown


# Each spawn bucket's heading in MISSION DETAILS, in the order they are
# written. The first two are the buckets whose ships are listed by name
# (_extract_spawn_roster); objectives stay a count.
_ROSTER_HEADERS: tuple[tuple[str, str], ...] = (
    (SPAWN_HOSTILE,   "Hostiles"),
    (SPAWN_FRIENDLY,  "Friendlies"),
)
_SPAWN_HEADERS = _ROSTER_HEADERS + ((SPAWN_OBJECTIVE, "Objectives"),)


def _format_spawn_lines(breakdown: SpawnBreakdown) -> list[str]:
    """Render a SpawnBreakdown as the MISSION DETAILS block lines.

    Emits up to three ``<EM4>...</EM4>`` lines: Hostiles, Friendlies,
    Objectives. Each non-empty named bucket lists its types alphabetically as
    ``Label xN``; empty buckets are omitted entirely.

    The Unknown bucket is intentionally NOT rendered (#187). It exists so an
    unclassified spawn group is not miscounted as a hostile, but a bare
    "Unknown: N" tells the player nothing actionable and reads as a bug — e.g.
    the cargo ship you recover in a Ling delivery surfaced as "Unknown: 1".
    Genuine player-hostile spawns are still recovered via
    ``_wrapper_hostile_fallback`` before they ever land in Unknown.
    """
    lines: list[str] = []
    for bucket, header in _SPAWN_HEADERS:
        items = breakdown.get(bucket) or {}
        if not items:
            continue
        # Sorted by the English label, so the order is the same in every
        # language and only the words change.
        parts = [f"{_t(lbl)} x{_span_text(cnt)}" for lbl, cnt in sorted(items.items())]
        lines.append(f"<EM4>{_t(header)}:</EM4> {', '.join(parts)}")
    return lines


def _merge_spawn_breakdowns_max(into: SpawnBreakdown, src: SpawnBreakdown) -> None:
    """Per-label MAX merge ``src`` into ``into``.

    Mirrors the pre-1.4.1 ``max(max_enemies, venemies)`` aggregation across
    desc-variant tiers: a single mission description can have easy / medium /
    hard variants with different spawn counts; we surface the worst case per
    type so a player sizing the mission sees the top-of-tier roster.
    """
    for bucket, items in src.items():
        target = into.setdefault(bucket, {})
        for label, count in items.items():
            low, high = _span(count)
            old_low, old_high = _span(target.get(label, 0))
            target[label] = _span_value(max(low, old_low), max(high, old_high))


# ── The ships a mission spawns, and its cooldown ──────────────────────────────
# A ship spawn option asks for ships by tags (a faction, a difficulty class, a
# model). The ships it can give are the ship entities that carry every one of
# its tags, a tag counting for each tag above it (AI/Faction/Criminal for
# AI/Faction), and none of its negative tags. The tag tree comes from
# Game2.dcb (src/utils/dcb_tags.py), saved by the extraction as
# DATAFORGE_TAGS_FILE; without it the Hostiles and Friendlies lines stay the
# spawn counts they were.
#
# Tags in these families set a ship up once it is picked (its behaviour,
# pilot skill, cargo, crew, the group it joins) and never pick it, so the
# match leaves them out: no ship carries a group identifier, and each of the
# others is on one ship at most (LIVE, Nov 2026). Missions/MissionModule and
# Missions/UnmannedAI look like set-up tags, but the escort and unmanned ships
# they pick carry them, so they count.
_SPAWN_SETUP_TAG_FAMILIES: tuple[str, ...] = (
    "AI/Spawning/Identifier",
    "AI/SkillDefinitions",
    "AI/Ship/SpawnFlags",
    "AI/CargoManifest",
    "AI/CrewManifest",
)
# Left out of a no-match label too: every PU spawn asks for the PU game mode.
_LABEL_SKIPPED_TAG_FAMILIES = _SPAWN_SETUP_TAG_FAMILIES + ("AI/Spawning/GameMode",)
# A no-match label's word order: difficulty, faction, then the rest as the
# option lists them ("Very Easy Ninetails", "Easy Criminal Large Combat Ship").
_LABEL_TAG_ORDER: tuple[str, ...] = ("AI/Ship/CombatClass/", "AI/Faction/")
# Model tags. Many mission records still ask for a ship by its model tag
# (Ship/Model/Hammerhead, Ship/Model/Constellation_Andromeda) while the newer
# AI ships carry only their series tag, so the exact match finds nothing
# although the ship is there. Such an option is matched again with the model
# named by the entity's file name instead (aegs_hammerhead_gs_pu_ai_crim,
# rsi_constellation_andromeda_gs_pu_ai_crim): 76 of LIVE's 206 options that
# matched nothing (Nov 2026).
_MODEL_TAG_PREFIXES: tuple[str, ...] = ("Ship/Model/", "Global/Ship/ShipModel/")


# CIG's misspellings in the tag names a type label is made of, put right
# before the name is split into words: ``CombatRaiting2`` reads ``Combat
# Rating 2`` (AI/Ship/CombatRaiting1 to 10, LIVE Nov 2026).
_TAG_NAME_FIXES: tuple[tuple["re.Pattern[str]", str], ...] = (
    (re.compile(r"Raiting(?=\d|$)"), "Rating "),
    (re.compile(r"Enemys\b"), "Enemies"),
)


def _tag_words(name: str) -> str:
    """A tag's name as words: ``VeryEasy`` -> ``Very Easy``,
    ``Cutlass_Black`` -> ``Cutlass Black``, with CIG's misspellings put
    right (_TAG_NAME_FIXES)."""
    for pattern, fix in _TAG_NAME_FIXES:
        name = pattern.sub(fix, name)
    return " ".join(re.sub(r"(?<=[a-z0-9])(?=[A-Z])|_+", " ", name).split())


class ShipSpawnIndex:
    """The ships a spawn option's tags can pick, by their in-game names.

    *tags* is the tag tree (``dcb_tags.load_tag_database``), *ships* each ship
    entity's own tags, name loc key, file stem and size
    (``build_ship_spawn_facts``; the stem and size may be left off), *loc*
    the strings of the language being generated and *fallback_loc* the
    English ones, for a name *loc* lacks. *per_type* is how many ships a
    type lists under Ship types before the middle ones are counted (the
    Enhancements tab's Ships per type), 0 for all of them.
    False when either is empty, which leaves the spawn lines as counts.
    """

    def __init__(self, tags: dict, ships: list, loc: dict, fallback_loc: dict | None = None,
                 per_type: int = 8):
        self._paths = tag_paths(tags)
        self._ships: list[tuple[frozenset, str, str]] = []
        self._sizes: dict[str, float] = {}
        self.per_type = per_type
        for own, key, *rest in ships:
            name = " ".join((loc.get(key) or (fallback_loc or {}).get(key) or "").split())
            if name:
                stem_text = f"_{rest[0].lower()}_" if rest else ""
                self._ships.append((with_ancestors(own, tags), name, stem_text))
                size = float(rest[1]) if len(rest) > 1 else 0.0
                self._sizes[name] = max(size, self._sizes.get(name, 0.0))
        self._picks: dict = {}

    def factions(self, positive) -> set[str]:
        """The factions a spawn option asks for, by their tag names
        (``Vanduul`` for AI/Faction/Vanduul, ``Criminal`` for one under
        AI/Faction/Criminal)."""
        out = set()
        for g in positive:
            parts = self._paths.get(g, "").split("/")
            if len(parts) > 2 and parts[0] == "AI" and parts[1] == "Faction":
                out.add(parts[2])
        return out

    def biggest_first(self, names) -> list[str]:
        """*names* by size, biggest first; equal sizes by name."""
        return sorted(names, key=lambda n: (-self._sizes.get(n, 0.0), n.casefold()))

    def _match(self, wanted, refused, stem_part: str = "") -> tuple[str, ...]:
        wanted = frozenset(wanted)
        found = {name for ship_tags, name, stem in self._ships
                 if wanted <= ship_tags and refused.isdisjoint(ship_tags)
                 and stem_part in stem}
        return tuple(sorted(found, key=str.casefold))

    def __bool__(self) -> bool:
        return bool(self._paths and self._ships)

    def pick(self, positive, negative) -> tuple[tuple[str, ...], str]:
        """``(names, label)`` for one spawn option: the names of the ships it
        can give, sorted and each once, and the label its tags make (its type,
        which names it when no ship matches and which a Simple summary of a
        big pool shows). Both empty when it asks for no tag that picks a ship.
        An option whose model tag no ship carries is matched again by the
        model's name in the entity file names (see _MODEL_TAG_PREFIXES)."""
        key = (tuple(positive), tuple(negative))
        if key in self._picks:
            return self._picks[key]
        wanted = [g for g in positive
                  if not self._paths.get(g, "").startswith(_SPAWN_SETUP_TAG_FAMILIES)]
        names: tuple[str, ...] = ()
        label = ""
        if wanted:
            refused = set(negative)
            names = self._match(wanted, refused)
            models = [g for g in wanted if self._paths.get(g, "").startswith(_MODEL_TAG_PREFIXES)]
            if not names and models:
                model = self._paths[models[0]].rsplit("/", 1)[-1].lower()
                names = self._match([g for g in wanted if g not in models], refused,
                                    f"_{model}_")
            label = self._label(wanted)
        self._picks[key] = (names, label)
        return names, label

    def _label(self, wanted) -> str:
        paths = [self._paths.get(g, "") for g in wanted]
        paths = [p for p in paths if p and not p.startswith(_LABEL_SKIPPED_TAG_FAMILIES)]
        paths.sort(key=lambda p: next(
            (i for i, prefix in enumerate(_LABEL_TAG_ORDER) if p.startswith(prefix)),
            len(_LABEL_TAG_ORDER)))
        words: list[str] = []
        for p in paths:
            phrase = _tag_words(p.rsplit("/", 1)[-1])
            if phrase and phrase.casefold() not in (w.casefold() for w in words):
                words.append(phrase)
        return " ".join(words)


def _ship_spawn_fact(xml_file) -> tuple[list[str], str, float]:
    """A ship entity's own tags (the root's ``<tags>``), its name loc key
    (``VehicleComponentParams`` ``vehicleName``) and its size, the volume of
    ``VehicleComponentParams``' ``maxBoundingBoxSize`` (0 without one), read
    only as far as that box, which sits near the top of every ship file."""
    own: list[str] = []
    key = ""
    depth = 0
    in_params = False
    with open(xml_file, "rb") as f:
        for event, el in ET.iterparse(f, events=("start", "end")):
            if event == "start":
                depth += 1
                if el.tag == "VehicleComponentParams":
                    key = el.get("vehicleName", "")
                    in_params = True
                elif in_params and el.tag == "maxBoundingBoxSize":
                    size = 1.0
                    for axis in ("x", "y", "z"):
                        try:
                            size *= max(float(el.get(axis, "0")), 0.0)
                        except ValueError:
                            size = 0.0
                    return own, key, size
            else:
                depth -= 1
                if el.tag == "VehicleComponentParams":
                    return own, key, 0.0
                if depth == 1 and el.tag == "tags":
                    own = [r.get("value", "") for r in el.findall("Reference")]
    return own, key, 0.0


def build_ship_spawn_facts(spaceships_dir: Path, xml_path_index: dict | None = None,
                           records_dir: Path | None = None) -> list[tuple]:
    """``(own tags, name loc key, file stem, size)`` for every ship entity a
    spawn could pick: AI and player versions alike, templates and ships with
    no name left out. The stem names the model where the tags do not (see
    _MODEL_TAG_PREFIXES), and the size orders a Simple summary's ships.
    XML facts only, so ``_cached_lookup`` keeps it per DataForge build."""
    if xml_path_index is not None and records_dir is not None:
        key = spaceships_dir.relative_to(records_dir).as_posix()
        files = sorted(Path(p) for p in xml_path_index.get(key, []))
    else:
        files = sorted(spaceships_dir.glob("*.xml"))
    facts = []
    for xml_file in open_ahead(files):
        if "_template" in xml_file.stem.lower():
            continue
        try:
            own, ref, size = _ship_spawn_fact(xml_file)
        except (ET.Error, OSError) as e:
            logger.debug(f"Ship spawn tags: skipped {xml_file.name}: {e}")
            continue
        if own and ref.startswith("@") and not _is_sentinel_loc_ref(ref):
            facts.append((own, ref[1:], xml_file.stem, size))
    logger.info(f"Ship spawn tags: {len(facts)} ships")
    return facts


# The ShipSpawnIndex the mission generators read, set by _run_gen_missions for
# its run (as _set_text_language sets _TEXT). None leaves spawn lines as counts.
_SHIP_SPAWNS: "ShipSpawnIndex | None" = None


def _set_ship_spawns(index: "ShipSpawnIndex | None") -> None:
    global _SHIP_SPAWNS
    _SHIP_SPAWNS = index if index else None


def _group_bucket(group: ET.Element, name: str, kind: str) -> tuple[str, str]:
    """A spawn group's (bucket, label): by its name, then by the property
    that holds it (see _wrapper_hostile_fallback)."""
    bucket, label = classify_spawn_group(name, kind)
    if bucket == SPAWN_UNKNOWN:
        fallback = _wrapper_hostile_fallback(group)
        if fallback is not None:
            bucket, label = fallback
    return bucket, label


def _npc_group_total(group: ET.Element, name: str) -> int:
    """How many NPCs an on-foot spawn group brings: its spawn caps, else an
    ``x N`` in its name."""
    total = 0
    for auto in group.findall(".//autoSpawnSettings"):
        max_spawns = auto.get("maxSpawns", "0")
        if max_spawns != "-1":
            total += max(_spawn_count(max_spawns, name, "maxSpawns"), 0)
        else:
            max_concurrent = auto.get("maxConcurrentSpawns", "0")
            if max_concurrent != "-1":
                total += max(_spawn_count(max_concurrent, name, "maxConcurrentSpawns"), 0)
    if total <= 0:
        m = re.search(r"x\s*(\d+)", name)
        if m:
            total = int(m.group(1))
    return total


def _ship_group_slots(group: ET.Element, name: str, ships: ShipSpawnIndex) -> "tuple | None":
    """A ship spawn group's slots, each a tuple of ``(amount, names, label)``
    choices the game picks one of; every slot spawns. None when a choice asks
    for no tag that picks a ship, so the group shows as a count instead."""
    slots = []
    for choices in _slot_options(group):
        slot = []
        for s in choices:
            amount = _spawn_count(s.get("concurrentAmount", "0"), name, "concurrentAmount")
            if amount <= 0:
                continue
            names, label = ships.pick(
                [r.get("value", "") for r in s.findall("./tags/tags/Reference")],
                [r.get("value", "") for r in s.findall("./negativeTags/tags/Reference")],
            )
            if not names and not label:
                return None
            slot.append((amount, names, label))
        if slot:
            slots.append(tuple(slot))
    return tuple(slots) or None


def _hostile_factions(element, ships: ShipSpawnIndex,
                      exclude_within: str | tuple[str, ...] | None = None,
                      chances: "dict[str, float] | None" = None) -> frozenset:
    """The factions *element*'s hostile ship groups ask for
    (ShipSpawnIndex.factions), a group whose chance is 0 left out, so
    _variant_names can tell a variant that spawns Vanduul from one that
    does not. *element* may be a list of scopes, as for
    _extract_spawn_counts."""
    out: set[str] = set()
    for sg in _groups_in(element, exclude_within, "SpawnDescription_ShipGroup"):
        name = sg.get("Name", "")
        if "turret" in name.lower() or _group_chance(sg, chances) <= 0:
            continue
        if _group_bucket(sg, name, "ship")[0] != SPAWN_HOSTILE:
            continue
        for options in _slot_options(sg):
            for s in options:
                out |= ships.factions(
                    [r.get("value", "") for r in s.findall("./tags/tags/Reference")])
    return frozenset(out)


def _shown_slot(slot: tuple) -> tuple:
    """A slot as it reads: a choice's label counts only where it shows (no
    ship matched, or a pool big enough to be its type), so two groups whose
    ships match but whose tags differ read, and merge, as one."""
    return tuple((amount, names, label if not names or len(names) > _POOL_AS_TYPE_OVER else "")
                 for amount, names, label in slot)


def _add_same_slots(slots: tuple) -> tuple:
    """*slots* (as they read, _shown_slot) with the slots that pick from the
    same ships, each at one amount, made one in the first one's place, their
    amounts added: a group of a 1-ship slot and a 2-ship slot with the same
    tags is 3 ships from that pool (``3x Criminal ship``, not ``1x Criminal
    ship and 2x Criminal ship``). A slot whose choices come at different
    amounts stays as it is."""
    out: list = []
    index: dict[tuple, int] = {}
    for slot in slots:
        amounts = {amount for amount, _, _ in slot}
        if len(amounts) != 1:
            out.append(slot)
            continue
        picks = tuple(sorted({(names, label) for _, names, label in slot}))
        if picks not in index:
            index[picks] = len(out)
            out.append(slot)
            continue
        first = out[index[picks]]
        total = first[0][0] + amounts.pop()
        out[index[picks]] = tuple((total, names, label) for _, names, label in first)
    return tuple(out)


def _extract_spawn_roster(element, ships: ShipSpawnIndex,
                          exclude_within: str | tuple[str, ...] | None = None,
                          chances: "dict[str, float] | None" = None) -> tuple:
    """The hostile and friendly spawn groups of *element*, each
    ``(bucket, label, ships, chance)``: *ships* the group's slots
    (_ship_group_slots), or an int, the count of an on-foot group or of a ship
    group with nothing to name, and *chance* the chance it comes
    (_spawn_chances; a group whose chance is 0 is left out). Ship groups come
    first, in file order; on-foot groups follow, one per label with their
    counts added. Objectives and unknown groups are left out (they stay in the
    spawn counts), and so are turrets, as _extract_spawn_counts leaves them
    out. Groups that read the same become one, their amounts added: four
    recipient groups of one ship each from one pool are four ships from it,
    and so are two whose ships match but whose tags differ (_shown_slot).
    Slots of one group that read the same become one too (_add_same_slots).
    *element* may be a list of scopes, as for _extract_spawn_counts."""
    ship_groups: dict[tuple, list] = {}
    for sg in _groups_in(element, exclude_within, "SpawnDescription_ShipGroup"):
        name = sg.get("Name", "")
        if "turret" in name.lower():
            continue
        chance = _group_chance(sg, chances)
        if chance <= 0:
            continue
        high = _ship_group_span(sg, name)[1]
        if high <= 0:
            continue
        bucket, label = _group_bucket(sg, name, "ship")
        if bucket not in (SPAWN_HOSTILE, SPAWN_FRIENDLY):
            continue
        slots = _ship_group_slots(sg, name, ships)
        if slots is None:
            entry = ship_groups.setdefault((bucket, label, None, chance), [None, 0])
            entry[1] += high
        else:
            shown = _add_same_slots(tuple(_shown_slot(slot) for slot in slots))
            key = (bucket, label, tuple(tuple(sorted(slot)) for slot in shown), chance)
            entry = ship_groups.setdefault(key, [shown, 0])
            entry[1] += 1
    groups: list = []
    for (bucket, label, _, chance), (slots, times) in ship_groups.items():
        if slots is None:
            groups.append((bucket, label, times, chance))
        else:
            groups.append((bucket, label, tuple(
                tuple((amount * times, names, pick_label) for amount, names, pick_label in slot)
                for slot in slots), chance))
    npc_totals: dict[tuple[str, str, float], int] = {}
    for ng in _groups_in(element, exclude_within, "SpawnDescription_NPC_Group"):
        chance = _group_chance(ng, chances)
        if chance <= 0:
            continue
        name = ng.get("Name", "")
        total = _npc_group_total(ng, name)
        if total <= 0:
            continue
        bucket, label = _group_bucket(ng, name, "npc")
        if bucket in (SPAWN_HOSTILE, SPAWN_FRIENDLY):
            npc_totals[(bucket, label, chance)] = npc_totals.get((bucket, label, chance), 0) + total
    groups.extend((bucket, label, total, chance)
                  for (bucket, label, chance), total in npc_totals.items())
    return tuple(groups)


# How _join_words joins a list, by kind: ship names (``A or B``, and with
# the serial comma ``A, B, or C``) and the parts of a wave that all spawn,
# on one line (``2x A and 3x B``, ``2x A, 3x B, and 1x C``). Each kind has
# its text for two items and for three or more, translated through _t, so
# each language orders the words its own way. Three or more get a text of
# their own (``{rest}``): English adds the serial comma there, and a
# language without one leaves it out.
_LIST_JOINS: dict[str, tuple[str, str]] = {
    "names": ("{items} or {last}", "{rest}, or {last}"),
    "parts": ("{items} and {last}", "{rest}, and {last}"),
}

# The indent of a ship list's lines: no-break spaces, so nothing that trims
# or collapses plain spaces can take it away. "and ..." lines sit at one
# step, the choices of a "one of:" at two.
_ROSTER_INDENT = "  "
# The spawn labels (_SPAWN_KEYWORD_TABLE) whose groups are numbered Wave 1,
# Wave 2, ..., in file order (_roster_block): hostile waves when a block has
# two or more, and target groups when a block has two or more and no waves.
_WAVE_LABEL = "Hostile Wave"
_TARGETS_LABEL = "Targets"
# A wave stays on one line only while no part of it names this many ships:
# a long list would run into the part after it.
_ONE_LINE_MAX_NAMES = 3
# A pool of more than this many ships is shown in a wave as its type, and
# its ships are named once under Ship types.
_POOL_AS_TYPE_OVER = 3
# Under Ship types, a type lists up to the Enhancements tab's Ships per type
# (AppSettings.SHIPS_PER_TYPE: 4, 8, 16, ... 128, or all) ships, biggest
# first; a bigger one lists (n - 2) // 2 at each end with the rest counted
# between them. 8 is the default: on LIVE 4-8 ships is a third of the types,
# 9-12 almost none and 13 or more the rest.
_SHIPS_PER_TYPE_DEFAULT = 8
_SHIPS_PER_TYPE_ALL = "all"


def _ships_per_type(value) -> int:
    """main()'s *ships_per_type* as a number of ships, 0 for all; anything
    that is neither a number of 4 or more nor "all" is the default."""
    if str(value).strip().lower() == _SHIPS_PER_TYPE_ALL:
        return 0
    try:
        number = int(value)
    except (TypeError, ValueError):
        return _SHIPS_PER_TYPE_DEFAULT
    return number if number >= 4 else _SHIPS_PER_TYPE_DEFAULT


def _join_words(parts: list[str], kind: str) -> str:
    """*parts* as one phrase, joined as _LIST_JOINS says for *kind*."""
    if len(parts) == 1:
        return parts[0]
    two, many = _LIST_JOINS[kind]
    head = ", ".join(parts[:-1])
    return _t(two if len(parts) == 2 else many, items=head, rest=head, last=parts[-1])


def _ship_kind(label: str) -> str:
    """A no-match label as a kind of ship: ``Very Easy Ninetails ship``, or
    the label as it is when it already ends in "ship"."""
    if label.casefold().endswith("ship"):
        return label
    return _t("{kind} ship", kind=label)


def _ship_types_block(pools: dict) -> list[str]:
    """The ship lists' Ship types: each type a wave named, once, its ships
    biggest first by bounding-box volume. A type of up to the index's
    *per_type* ships (all of them at 0) lists them all
    (``- Easy Criminal ship: Drake Cutlass Black, ..., Anvil Arrow``); a
    bigger one lists (per_type - 2) // 2 at each end and counts the rest
    between them (``- Hard Criminal Combat Ship: Crusader A1 Spirit, Aegis
    Vanguard Harbinger, Aegis Vanguard Warden, (… 7 others), Esperia Talon,
    Esperia Talon Shrike, Anvil Arrow``). The DataForge records hold no ship
    mass, and volume ranked better than length on LIVE's types. *pools* maps
    each pool (``(type, ships)``) to the name it reads as (_ship_pools), in
    the order the waves name them."""
    if not pools:
        return []
    per_type = _SHIP_SPAWNS.per_type if _SHIP_SPAWNS else _SHIPS_PER_TYPE_DEFAULT
    lines = [f"<EM4>{_t('Ship types')}:</EM4>"]
    for (_, names), shown in pools.items():
        ordered = _SHIP_SPAWNS.biggest_first(names) if _SHIP_SPAWNS else sorted(names)
        if per_type and len(ordered) > per_type:
            ends = (per_type - 2) // 2
            others = _t("(… {count} others)", count=len(ordered) - 2 * ends)
            ordered = ordered[:ends] + [others] + ordered[-ends:]
        text = _t("{kind}: {ships}", kind=shown, ships=", ".join(ordered))
        lines.append(f"- {text}")
    return lines


def _typed_pool(names: tuple, label: str) -> str:
    """The type a pool reads as in its wave (``Very Hard Criminal Large Combat
    Ship``) when it has more than _POOL_AS_TYPE_OVER ships and a type, else
    "". Without a ship index (a test's own groups) every pool is listed."""
    if _SHIP_SPAWNS and label and len(names) > _POOL_AS_TYPE_OVER:
        return _ship_kind(label)
    return ""


def _ship_pools(groups) -> dict:
    """Each pool *groups* show as a type, ``(type, ships)``, mapped to the name
    it reads as: its type, or, where pools with different ships share a type
    (their tags differ only in what they leave out), the type numbered in the
    order the groups name them (``Criminal ship 1``, ``Criminal ship 2``).
    Pools with the same ships are one. _slot_choices names the pools by it
    and _ship_types_block lists them."""
    found: dict[tuple[str, tuple], None] = {}
    for group in groups:
        if isinstance(group[2], int):
            continue
        for slot in group[2]:
            for _, names, label in slot:
                kind = _typed_pool(names, label)
                if kind:
                    found.setdefault((kind, names), None)
    per_kind: dict[str, int] = {}
    for kind, _ in found:
        per_kind[kind] = per_kind.get(kind, 0) + 1
    seen: dict[str, int] = {}
    pools: dict = {}
    for kind, names in found:
        if per_kind[kind] > 1:
            seen[kind] = seen.get(kind, 0) + 1
            pools[(kind, names)] = f"{kind} {seen[kind]}"
        else:
            pools[(kind, names)] = kind
    return pools


def _slot_choices(slot: tuple, pools: "dict | None" = None) -> list[tuple[str, int]]:
    """A slot's choices as ``(text, how many ships it names)``: equal ships at
    different amounts become a range, choices at one amount share one list,
    and a list reads ``2-3x of A, B, or C`` so the count is not taken for a
    count of each. A choice no ship matches names its kind of ship, and a
    pool big enough to be its type (_typed_pool) reads as the name *pools*
    gives it (_ship_pools), which counts as one name."""
    ranges: dict[tuple, list[int]] = {}
    for amount, names, label in slot:
        low_high = ranges.setdefault((names, label), [amount, amount])
        low_high[0] = min(low_high[0], amount)
        low_high[1] = max(low_high[1], amount)
    by_amount: dict[tuple[int, int], tuple[list[str], list[str]]] = {}
    for (names, label), (low, high) in ranges.items():
        named, kinds = by_amount.setdefault((low, high), ([], []))
        kind = _typed_pool(names, label)
        if not names:
            kind = _ship_kind(label) if label else ""
        elif kind:
            kind = (pools or {}).get((kind, names), kind)
        else:
            named.extend(n for n in names if n not in named)
            continue
        if kind and kind not in kinds:
            kinds.append(kind)
    out = []
    for (low, high), (named, kinds) in by_amount.items():
        items = sorted(named, key=str.casefold) + kinds
        amount = f"{low}" if low == high else f"{low}-{high}"
        what = _join_words(items, "names")
        text = _t("{count}x of {ships}", count=amount, ships=what) if len(items) > 1 \
            else f"{amount}x {what}"
        out.append((text, len(items)))
    return out


def _format_roster_group(group: tuple, label: str | None = None,
                         pools: "dict | None" = None) -> str:
    """One group's lines, *label* (or the group's own, translated) leading,
    with its chance when it comes only by chance (``- Ace Pilots (10%
    chance): ...``); *pools* names the pools shown as types (_ship_pools).

    A group whose every slot is a single choice, with no long list in it,
    is one line (``- Wave 2: 3x A, 1x of B or C, and 3x D``). Otherwise each
    choice gets a line: ``- Hostile Wave, one of:`` with its choices under
    it, and each further slot an ``and ...`` line (``and one of:`` with its
    own choices under it when it has several). On-foot groups and ship
    groups with nothing to name are counts (``- Soldiers x6``).
    """
    key, ships = group[1], group[2]
    chance = group[3] if len(group) > 3 else 1.0
    name = label or _t(key)
    if chance < 1:
        name = _t("{label} ({chance} chance)", label=name, chance=_chance_text(chance))
    if isinstance(ships, int):
        return f"- {name} x{ships}"
    slots = [_slot_choices(slot, pools) for slot in ships]
    if all(len(choices) == 1 for choices in slots) and (
            len(slots) == 1 or all(c[0][1] < _ONE_LINE_MAX_NAMES for c in slots)):
        return f"- {name}: " + _join_words([c[0][0] for c in slots], "parts")
    inner = _ROSTER_INDENT * 2
    lines: list[str] = []
    for i, choices in enumerate(slots):
        texts = [text for text, _ in choices]
        if i == 0 and len(texts) == 1:
            lines += [f"- {name}:", _ROSTER_INDENT + texts[0]]
        elif i == 0:
            lines.append("- " + _t("{label}, one of:", label=name))
            lines += [inner + text for text in texts]
        elif len(texts) == 1:
            lines.append(_ROSTER_INDENT + _t("and {item}", item=texts[0]))
        else:
            lines.append(_ROSTER_INDENT + _t("and one of:"))
            lines += [inner + text for text in texts]
    return "\\n".join(lines)


def _variant_suffix(numbers: list[int], names: "list[str] | None" = None) -> str:
    """The variants *numbers* (1-based) stand for: their names (_variant_names)
    joined with `` / ``, or ``variant 2`` / ``variants 1, 3`` when none has a
    name (one without a name among named ones is ``variant N``)."""
    labels = [names[n - 1] if names else "" for n in numbers]
    if any(labels):
        return " / ".join(label or _t("variant {n}", n=n) for label, n in zip(labels, numbers))
    joined = ", ".join(str(n) for n in numbers)
    return _t("variant {n}", n=joined) if len(numbers) == 1 else _t("variants {n}", n=joined)


# The tokens of a contract's debugName that name where it runs
# (scan_contract_generators' _extract_system). Its system_name falls back to
# the handler's debugName when it has none, which names no place.
_SYSTEM_TOKENS = frozenset({"Stanton", "Pyro", "Nyx", "Desert", "ArcCorp", "Crusader"})


def _is_system_name(name: str) -> bool:
    """True for a system_name that names a place (``Nyx``, ``Nyx/Stanton``,
    ``Pyro RegionA``), not a handler's debugName."""
    first = (name or "").split(" ")[0]
    return bool(first) and all(part in _SYSTEM_TOKENS for part in first.split("/"))


# ── Regions: CIG's contract regions and the places in them ───────────────────
# Pyro's contracts are split into Regions A to D: a contract's debugName
# carries the token (HeadHunters_..._Pyro_RegionB_...), which _extract_system
# keeps in system_name (``Pyro RegionB``), and its locations are found by the
# region's tag (Missions/LocationType/System/Pyro/Regions/RegionB). The
# mission location templates (missiondata/pu_locations) carry that tag on the
# region's caves, outposts and stations, so _region_places can name each
# region's planets and stations. The text says ``Pyro Region B`` and ``Pyro
# Regions B, C, D`` (_place_names), and a Regions block after the flavour text
# (_regions_block) says where each region it names is.
_REGION_TOKEN = re.compile(r"Region([A-Z]\d*)")


def _region_key(system_name: str) -> "tuple[str, str] | None":
    """``("Pyro", "RegionB")`` for ``Pyro RegionB``, None for a name with no region."""
    parts = (system_name or "").split(" ")
    if len(parts) == 2 and _REGION_TOKEN.fullmatch(parts[1]):
        return parts[0], parts[1]
    return None


def _place_names(names) -> str:
    """*names* (system_names) as the text shows them, each once, in order:
    ``Stanton``, ``Pyro Region B``, and a system's several regions as one
    ``Pyro Regions B, C, D``."""
    order: list[tuple[str, str]] = []
    regions: dict[str, list[str]] = {}
    for name in names:
        key = _region_key(name)
        if key is None:
            order.append(("place", name))
            continue
        system, token = key
        if system not in regions:
            regions[system] = []
            order.append(("regions", system))
        letter = token[len("Region"):]
        if letter not in regions[system]:
            regions[system].append(letter)
    out = []
    for kind, value in order:
        if kind == "place":
            out.append(value)
            continue
        letters = sorted(regions[value])
        out.append(_t("{system} Region {name}", system=value, name=letters[0])
                   if len(letters) == 1
                   else _t("{system} Regions {names}", system=value, names=", ".join(letters)))
    return ", ".join(dict.fromkeys(out))


def build_location_region_facts(locations_dir: Path, xml_path_index: dict | None = None,
                                records_dir: Path | None = None) -> list[tuple]:
    """``(file stem, tag GUIDs, ((tag, loc string), ...))`` for every mission
    location template under *locations_dir* (missiondata/pu_locations): its
    ``generalTags`` and its string variants (name, address). XML facts only,
    so ``_cached_lookup`` keeps it per DataForge build; _region_places reads
    it with the tag tree and the run's strings."""
    if not locations_dir.exists():
        return []
    files = (
        _index_rglob(xml_path_index, locations_dir, records_dir)
        if xml_path_index is not None and records_dir is not None
        else locations_dir.rglob("*.xml")
    )
    facts = []
    for xml_file in open_ahead(sorted(Path(f) for f in files)):
        try:
            root = _parse_xml_file(xml_file)
        except (ET.Error, OSError) as e:
            logger.debug(f"Location regions: skipped {Path(xml_file).name}: {e}")
            continue
        tags = tuple(r.get("value", "")
                     for r in root.findall("./locationData/generalTags/tags/Reference"))
        strings = tuple((v.get("tag", ""), v.get("string", ""))
                        for v in root.iter("MissionStringVariant"))
        if tags:
            facts.append((Path(xml_file).stem.lower(), tags, strings))
    logger.info(f"Location regions: {len(facts)} location templates")
    return facts


_SYSTEM_TAG = re.compile(r"Missions/LocationType/System/([^/]+)/([^/]+)")
_REGION_TAG = re.compile(r"Missions/LocationType/System/([^/]+)/Regions/(Region[A-Z]\d*)")
_STATION_TAG = re.compile(r"Missions/LocationType/Station/[^/]+/[^/]+/[^/]+")
_LOCATION_NAME_TAG = "Missions/Text/Name"


def _region_places(facts: list, tags: dict, loc: dict,
                   fallback_loc: dict | None = None) -> dict:
    """Each region's ``(planets, stations)``, keyed ``(system, token)``.

    A planet is a body one of the region's caves or outposts is on (its
    ``System/Pyro/Pyro3`` tag), a moon counting as its planet (Pyro5a is
    Pyro V), named from the strings (``Pyro3=Bloom``); a station's records
    never add one, since some carry a stray body tag (Patch City's hangar is
    tagged Bloom, a Gaslight room Monox). A station is in the regions its main
    record carries, the shortest-named record with its station tag
    (reststop_..._p3_leo_orb, not ..._orb_clinic), named by that record's
    name string: one of its rooms tagged for another region (an Orbituary
    room tagged C) does not move it. On LIVE (Nov 2026): A Pyro I, Monox;
    Checkmate, Patch City. B Bloom; Orbituary, Starlight Service Station.
    C Pyro IV, Pyro V; Gaslight. D Terminus; Ruin Station. Rat's Nest, Rod's
    Fuel and the Terminus stops other than Ruin Station carry no region."""
    if not facts or not tags:
        return {}
    paths = tag_paths(tags)

    def text(key: str) -> str:
        key = key.lstrip("@")
        return " ".join((loc.get(key) or (fallback_loc or {}).get(key) or "").split())

    planets: dict[tuple, set] = {}
    main_station: dict[str, tuple] = {}
    for stem, guids, strings in facts:
        tag_texts = [paths.get(g, "") for g in guids]
        keys = [m.groups() for m in (_REGION_TAG.fullmatch(p) for p in tag_texts) if m]
        station = next((p for p in tag_texts if _STATION_TAG.fullmatch(p)), None)
        if station:
            name = next((text(s) for t, s in strings if paths.get(t, "") == _LOCATION_NAME_TAG), "")
            if station not in main_station or (len(stem), stem) < main_station[station][:2]:
                main_station[station] = (len(stem), stem, name, tuple(keys))
            continue
        for p in tag_texts:
            m = _SYSTEM_TAG.fullmatch(p)
            if m and m.group(2) != "Regions":
                body = re.sub(r"(?<=\d)[a-z]$", "", m.group(2))
                for key in keys:
                    planets.setdefault(key, set()).add(body)
    stations: dict[tuple, set] = {}
    for _, _, name, keys in main_station.values():
        for key in keys:
            if name:
                stations.setdefault(key, set()).add(name)

    def body_order(body: str):
        return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", body)]

    out = {}
    for key in set(planets) | set(stations):
        names = [text(b) or b for b in sorted(planets.get(key, ()), key=body_order)]
        out[key] = (list(dict.fromkeys(names)),
                    sorted(stations.get(key, ()), key=str.casefold))
    return out


# The regions' places for the missions run, set by _run_gen_missions (as
# _SHIP_SPAWNS is). Empty without the tag tree or the location templates.
_REGION_PLACES: dict = {}


def _set_region_places(places: dict) -> None:
    global _REGION_PLACES
    _REGION_PLACES = places or {}


def _regions_block(keys) -> list[str]:
    """The Regions block for the regions *keys* name (``(system, token)``):
    ``- Pyro Region B: Bloom; Orbituary, Starlight Service Station``, one
    line per region the index knows, in order; nothing when none is known."""
    lines = []
    for key in sorted(set(keys)):
        planets, stations = _REGION_PLACES.get(key, ((), ()))
        parts = [", ".join(group) for group in (planets, stations) if group]
        if parts:
            lines.append(f"- {_place_names([' '.join(key)])}: {'; '.join(parts)}")
    return [f"<EM4>{_t('Regions')}:</EM4>"] + lines if lines else []


# The faction _variant_names names a variant by when nothing else tells it
# apart: the Vanduul contracts beside a mission's human ones (CIG's _V
# contracts, CFP_Patrol_Nyx_Easy_V), read from the ships it spawns.
_VANDUUL_FACTION = "Vanduul"


def _place_parts(system_name: str) -> list[str]:
    """The places a system_name runs in, one per system: ``Nyx/Stanton`` is
    ``Nyx`` and ``Stanton``, and a region stays with its system (``Pyro
    RegionB``), so two regions of one system are not one place."""
    first, _, rest = (system_name or "").partition(" ")
    return [" ".join(p for p in (part, rest) if p) for part in first.split("/") if part]


def _variant_names(members: list[list], regions: "list | None" = None) -> list[str]:
    """A name for each group of variants that read alike (*members*, each a
    list of ContractVariant): its star systems where they tell the groups
    apart (``Stanton, Pyro``, ``Pyro Regions B, C, D``, _place_names), with
    the combat rating added where it tells every group sharing them apart
    (``Nyx, Combat 4/7``, the rating alone when all share one system), else
    ``Vanduul`` on the groups that spawn Vanduul where the others sharing
    their systems, or some of them, do not (``Nyx`` and ``Nyx, Vanduul``;
    ``Stanton, Nyx, Pyro`` and ``Nyx, Vanduul``), and a number only
    where none of these does (``Nyx #1``, ``Nyx #2``); "" for a group with no
    name at all, which _variant_suffix numbers. *regions*, when given, gets
    each group's list of the regions its name mentions (``(system, token)``)."""
    def joined(values) -> str:
        return ", ".join(dict.fromkeys(v for v in values if v))

    def combat(variants) -> str:
        parts = ((v.difficulty or "").split(" | ")[0] for v in variants)
        return joined(p for p in parts if p.startswith(_t("Combat")))

    places = [[v.system_name for v in group if _is_system_name(v.system_name)]
              for group in members]
    systems = [_place_names(names) for names in places]
    # One system for all tells none of them apart, unless the Vanduul name
    # needs it beside them.
    one_system = len(set(systems)) == 1
    combats = [combat(group) for group in members]
    vanduul = [bool(group) and all(_VANDUUL_FACTION in v.hostile_factions for v in group)
               for group in members]
    names = []
    for i, s in enumerate(systems):
        sharing = [j for j, s2 in enumerate(systems) if s2 == s]
        ratings = [combats[j] for j in sharing]
        base = "" if one_system else s
        if len(sharing) == 1 and base:
            names.append(base)
        elif all(ratings) and len(set(ratings)) == len(ratings):
            names.append(", ".join(p for p in (base, combats[i]) if p))
        elif len(sharing) > 1 and any(vanduul[j] for j in sharing) \
                and not all(vanduul[j] for j in sharing):
            names.append(", ".join(p for p in (s, _VANDUUL_FACTION if vanduul[i] else "") if p))
        else:
            names.append(base)
    # A Vanduul group named by systems another group also runs in is Vanduul
    # there too: the Headhunters ambush's Nyx-only Vanduul contract beside
    # its Stanton, Nyx, Pyro one reads "Nyx, Vanduul", not a second "Nyx".
    where = [{part for name in group_places for part in _place_parts(name)}
             for group_places in places]
    for i, name in enumerate(names):
        if vanduul[i] and name and name == systems[i] and any(
                not vanduul[j] and where[i] & where[j] for j in range(len(names)) if j != i):
            names[i] = f"{name}, {_VANDUUL_FACTION}"
    if regions is not None:
        regions.extend(
            [key for key in map(_region_key, group_places) if key]
            if s and name.startswith(s) else []
            for group_places, s, name in zip(places, systems, names))
    counts = {n: names.count(n) for n in names}
    seen: dict[str, int] = {}
    out = []
    for n in names:
        if n and counts[n] > 1:
            # "#1", so the number is not read as part of a region's name
            # ("Pyro Regions A, B, C, D #1", not "... D 1").
            seen[n] = seen.get(n, 0) + 1
            n = f"{n} #{seen[n]}"
        out.append(n)
    return out


def _cooldown_minutes(value) -> int:
    try:
        return max(int(round(float(value))), 0)
    except (TypeError, ValueError):
        return 0


def _extract_cooldown(availability: "ET.Element | None",
                      contract: "ET.Element | None" = None) -> "tuple[int, int] | None":
    """``(personal, abandoned)`` cooldown in minutes, personal 0 when the
    mission has none. *availability* holds the attributes (a contract
    handler's ``defaultAvailability``, or a pu_missions record's root);
    *contract*'s own ``paramOverrides`` win over it. None when there is no
    *availability*."""
    if availability is None:
        return None
    has = availability.get("hasPersonalCooldown", "0") == "1"
    personal = _cooldown_minutes(availability.get("personalCooldownTime"))
    abandoned = _cooldown_minutes(availability.get("abandonedCooldownTime"))
    if contract is not None:
        for p in contract.findall("./paramOverrides/boolParamOverrides/ContractBoolParam"):
            if p.get("param") == "HasPersonalCooldown":
                has = p.get("value") == "1"
        for p in contract.findall("./paramOverrides/intParamOverrides/ContractIntParam"):
            if p.get("param") == "PersonalCooldownTime":
                personal = _cooldown_minutes(p.get("value"))
            elif p.get("param") == "AbandonedCooldownTime":
                abandoned = _cooldown_minutes(p.get("value"))
    return (personal if has else 0), abandoned


def _format_minutes(minutes: int) -> str:
    """``45 min``, ``1 h``, ``1 h 30 min``, ``2 d``. Units are not translated,
    as elsewhere in this script."""
    if minutes < 60:
        return f"{minutes} min"
    if minutes % 1440 == 0:
        return f"{minutes // 1440} d"
    hours, rest = divmod(minutes, 60)
    return f"{hours} h" if not rest else f"{hours} h {rest} min"


def _ace_chances(variants) -> list[float]:
    """Each variant's chance of an ace pilot: 0 without one in its spawns,
    else its ``ace_chance`` (1 for certain)."""
    return [v.ace_chance if "Ace Pilots" in (v.spawns or {}).get(SPAWN_HOSTILE, {}) else 0.0
            for v in variants]


def _ace_line_text(chances: list[float]) -> str:
    """The Ace Pilot line's value for a description's variants: ``Yes`` when
    every one has an ace for certain, ``10% chance`` when each has the same
    chance, ``up to 33% chance`` otherwise, and "" when none can have one."""
    if not any(chances):
        return ""
    if all(c >= 1 for c in chances):
        return _t("Yes")
    if len(set(chances)) == 1:
        return _t("{chance} chance", chance=_chance_text(chances[0]))
    return _t("up to {chance} chance", chance=_chance_text(max(chances)))


# An abandon cooldown this short is CIG's default and is left out of the
# Cooldown line (421 missions on LIVE showed "None (abandon: 1 min)").
_ABANDON_SHOWN_OVER = 1


def _format_cooldown(cooldown: "tuple[int, int]") -> str:
    """``1 h``, ``1 h (abandon: 15 min)`` when abandoning differs and takes
    more than _ABANDON_SHOWN_OVER minutes, or ``None``."""
    personal, abandoned = cooldown
    text = _format_minutes(personal) if personal else _t("None")
    if abandoned > _ABANDON_SHOWN_OVER and abandoned != personal:
        text += f" ({_t('abandon: {time}', time=_format_minutes(abandoned))})"
    return text


def _roster_block(header: str, groups: tuple, numbers: "list[int] | None" = None,
                  pools: "dict | None" = None, names: "list[str] | None" = None) -> list[str]:
    """A Hostiles or Friendlies heading and its bullets; the heading names
    the variants it is for when *numbers* is given (by *names*, see
    _variant_suffix). Two or more hostile waves are numbered, Wave 1, Wave
    2, ..., in the order the game lists them, and so are two or more target
    groups in a block with no wave (a patrol's hotspots); any other label
    that repeats, target groups beside a wave among them, is numbered after
    its label (``Reinforcements 1``, ``Reinforcements 2``). A lone group
    keeps its label. *pools* names the pools shown as types (_ship_pools)."""
    head = _t(header) if not numbers else f"{_t(header)} ({_variant_suffix(numbers, names)})"
    counts: dict[str, int] = {}
    for g in groups:
        counts[g[1]] = counts.get(g[1], 0) + 1
    lines = [f"<EM4>{head}:</EM4>"]
    seen: dict[str, int] = {}
    for g in groups:
        label = None
        if counts[g[1]] > 1:
            seen[g[1]] = seen.get(g[1], 0) + 1
            if g[1] == _WAVE_LABEL or (g[1] == _TARGETS_LABEL and not counts.get(_WAVE_LABEL)):
                label = _t("Wave {n}", n=seen[g[1]])
            else:
                label = _t("{label} {n}", label=_t(g[1]), n=seen[g[1]])
        lines.append(_format_roster_group(g, label, pools))
    return lines


def _by_value(values: list) -> list[tuple[object, list[int]]]:
    """``[(value, [variant numbers])]``: each distinct value with the
    1-based numbers of the variants that have it, in first-seen order."""
    out: dict = {}
    for number, value in enumerate(values, 1):
        out.setdefault(value, []).append(number)
    return list(out.items())


def _variant_detail_lines(variants: list, show_spawns: bool, show_cooldown: bool,
                          named_regions: "set | None" = None) -> tuple[list[str], list[str]]:
    """The roster lines and the cooldown line for one description's variants.

    Variants are grouped by what these lines show of them, so two variants
    that show the same are one, and a line that is the same for every
    variant names none. A group is named by what tells it apart
    (_variant_names: its star systems, else its combat rating, else a
    number). *named_regions*, when given, gets the regions the written
    lines name, for _regions_block. Returns ``(roster lines, cooldown lines)``.
    """
    # Each variant as what these lines show of it: its groups per
    # _ROSTER_HEADERS bucket, then its cooldown.
    displays = [
        tuple(tuple(g for g in v.roster if g[0] == bucket) if show_spawns else ()
              for bucket, _ in _ROSTER_HEADERS)
        + (v.cooldown if show_cooldown else None,)
        for v in variants
    ]
    shown = list(dict.fromkeys(displays))
    group_regions: list = []
    names = _variant_names([[v for v, d in zip(variants, displays) if d == s] for s in shown],
                           group_regions)
    named: set[int] = set()
    blocks = []
    for index, (_, header) in enumerate(_ROSTER_HEADERS):
        values = _by_value([s[index] for s in shown])
        blocks += [(header, groups, numbers if len(values) > 1 else None)
                   for groups, numbers in values if groups]
    pools = _ship_pools(g for _, groups, _ in blocks for g in groups)
    roster_lines: list[str] = []
    for header, groups, numbers in blocks:
        roster_lines.extend(_roster_block(header, groups, numbers, pools, names))
        named.update(numbers or ())
    roster_lines.extend(_ship_types_block(pools))
    cooldown_lines: list[str] = []
    values = [(cd, numbers) for cd, numbers in _by_value([s[-1] for s in shown]) if cd is not None]
    if values:
        if len(values) == 1 and len(values[0][1]) == len(shown):
            text = _format_cooldown(values[0][0])
        else:
            text = "; ".join(f"{_variant_suffix(numbers, names)}: {_format_cooldown(cd)}"
                             for cd, numbers in values)
            for _, numbers in values:
                named.update(numbers)
        cooldown_lines.append(f"<EM4>{_t('Cooldown')}:</EM4> {text}")
    if named_regions is not None:
        for number in named:
            named_regions.update(group_regions[number - 1])
    return roster_lines, cooldown_lines


def _extract_turret_info(root: ET.Element) -> str | None:
    """Return a formatted ``count (hostility)`` for mission turrets, or None.

    Two CIG signal sources, used together:

    1. ``SpawnDescription_ShipGroup Name="Turrets"`` — the mission spawns
       turret entities at the location. ~119/2558 pu_missions in 4.7 use
       this. The ``concurrentAmount`` on each ``SpawnDescription_Ship``
       child gives the count.
    2. ``MissionProperty missionVariableName="OverrideTurretHosility_BP"``
       (note CIG's spelling — "Hosility", not "Hostility") with a Boolean
       value. ~8 missions set this. ``value="1"`` means the mission
       deliberately wants its turrets hostile to the player; only seen as
       ``"1"`` in the live 4.7 dataset, so a friendly explicit override is
       hypothetical until observed.

    Hostility default is "hostile" — when a mission spawns turrets without
    an explicit override, you're almost always going to a hostile location
    where the turrets are defending the target. Players answering "what
    should I expect" are best served by the conservative warning. Friendly
    turret cases will get a ``(friendly)`` qualifier if/when CIG ever ships
    one.

    Returns:
        ``"4 (hostile)"`` / ``"2 (friendly)"`` / ``"present (hostile)"``
        when a count is unavailable but the override flag was set, or
        ``None`` when the mission has no turret references at all.
    """
    turret_count = 0
    for sg in root.findall(".//SpawnDescription_ShipGroup"):
        name = sg.get("Name", "").lower()
        if "turret" not in name:
            continue
        ships = sg.findall(".//SpawnDescription_Ship")
        turret_count += sum(int(s.get("concurrentAmount", "0")) for s in ships)

    explicit_hostility: bool | None = None
    for prop in root.findall(".//MissionProperty"):
        if prop.get("missionVariableName") == "OverrideTurretHosility_BP":
            val_el = prop.find(".//MissionPropertyValue_Boolean")
            if val_el is not None:
                explicit_hostility = val_el.get("value") == "1"
            break

    if turret_count == 0 and explicit_hostility is None:
        return None

    count_str = str(turret_count) if turret_count > 0 else _t("present")

    if explicit_hostility is False:
        return f"{count_str} ({_t('friendly')})"
    return f"{count_str} ({_t('hostile')})"


def _parse_difficulty_rating(value: str) -> int:
    """Extract the trailing numeric rating from a difficulty attribute value.

    Example: 'Hard_PvE_or_Easy_PvP_action_5' → 5
    """
    if not value:
        return 0
    parts = value.rsplit("_", 1)
    if len(parts) == 2 and parts[1].isdigit():
        return int(parts[1])
    return 0


def _extract_difficulty(element: ET.Element) -> str:
    """Extract difficulty rating from a ContractDifficulty element or missionDifficulty attribute.

    For contract generators: parses the 4-axis ContractDifficulty element.
    For pu_missions: falls back to the simple missionDifficulty integer attribute.

    Returns a formatted difficulty string, or empty string if not available.
    """
    # Try ContractDifficulty element first (contract generators)
    diff_elem = element.find(".//ContractDifficulty")
    if diff_elem is not None:
        combat = _parse_difficulty_rating(diff_elem.get("mechanicalSkill", ""))
        complexity = _parse_difficulty_rating(diff_elem.get("mentalLoad", ""))
        risk = _parse_difficulty_rating(diff_elem.get("riskOfLoss", ""))
        knowledge = _parse_difficulty_rating(diff_elem.get("gameKnowledge", ""))
        if any([combat, complexity, risk, knowledge]):
            parts = []
            if combat:
                parts.append(f"{_t('Combat')} {combat}/7")
            if complexity:
                parts.append(f"{_t('Complexity')} {complexity}/7")
            if risk:
                parts.append(f"{_t('Risk')} {risk}/7")
            if knowledge:
                parts.append(f"{_t('Knowledge')} {knowledge}/7")
            return " | ".join(parts)

    # Fallback: simple missionDifficulty attribute (pu_missions)
    diff_val = element.get("missionDifficulty", "-1")
    if diff_val and diff_val != "-1":
        try:
            return f"{int(diff_val)}/7"
        except ValueError:
            pass

    return ""


def _rep_reward_line(field_name: str, amount_str: str, rep_xp_label: str, track: str = "") -> str:
    """Render one reputation-reward line for a MISSION DETAILS body.

    *field_name* is the rank / standing name when known (e.g. ``"Neutral"``),
    otherwise ``""``. *amount_str* is the pre-formatted amount, e.g. ``"500"``,
    ``"500–4,000"``, or ``"-100"``. A leading ``"+"`` is deliberately never
    added for a reward gain (issue #319: it read as confusing rather than
    informative next to a plain number), while a penalty still shows its own
    ``"-"`` sign. The configured reputation label (``rep_xp_label``, default
    ``"Rep"``) becomes the field name when no rank is known, and the trailing
    unit otherwise; it is never doubled. The literal ``"XP"`` is never
    emitted: the label is the single source of the unit word, so renaming it
    (Enhancements tab) flows through every mission body (issue #102).

    *track* is the reputation TRACK a faction's rank belongs to (e.g.
    "Security" vs the generic Contractor/Standing track — some factions have
    multiple; see issue #161) and, when known, is appended in parentheses
    after the unit so a shared field name/label is never ambiguous about
    which track it feeds. Suppressed when it's identical to *field_name*
    (some ranks are named the same as their own track, e.g. Contractor rank 2
    of the Contractor track, "Contractor: 200 Rep (Contractor)" would just
    repeat itself with no new information).
    """
    suffix = f" ({track})" if track and track != field_name else ""
    if field_name and field_name != rep_xp_label:
        return f"<EM4>{field_name}:</EM4> {amount_str} {rep_xp_label}{suffix}"
    return f"<EM4>{rep_xp_label}:</EM4> {amount_str}{suffix}"


def _extract_mission_flags(root: ET.Element) -> list[str]:
    """Extract boolean mission flags from a MissionBrokerEntry XML root.

    Returns list of flag strings like 'Chain', 'Starter', 'Unique'.
    """
    null_uuid = "00000000-0000-0000-0000-000000000000"
    flags = []

    linked = root.get("linkedMission", null_uuid)
    if linked != null_uuid:
        flags.append("Chain")

    if root.get("tutorial") == "1":
        flags.append("Starter")

    if root.get("onceOnly") == "1":
        flags.append("Unique")

    return flags


def enhancements_mission(root: ET.Element, reputation_lookup: dict[str, int] | None = None,
                         rep_xp_label: str = _DEFAULT_REP_XP_LABEL,
                         show_fields: "dict | None" = None,
                         spawn_ambiguous_keys: "set[str] | None" = None) -> str:
    """Extract mission/contract reward stats (aUEC + Reputation XP) and flags.

    Extracts:
    - Engagement Type (FPS / Ship / FPS & Ship) from the mission loc_key
    - aUEC mission reward amount
    - Reputation XP from reward UUID references using the reputation_lookup table
    - Mission flags (Chain, Starter, Unique)
    """
    lines = []
    reputation_lookup = reputation_lookup or {}

    def _show(f: str) -> bool:
        return bool((show_fields or {}).get(f, True))

    try:
        loc_key = _mission_loc_key(root) or _loc_key(root)
        lines.append(f"<EM4>{_t('Engagement Type')}:</EM4> {_t(_classify_mission_engagement(loc_key))}")

        flags = _extract_mission_flags(root)
        if _show("mission_type"):
            lines.append(f"<EM4>{_t('Mission Type')}:</EM4> {', '.join(_t(f) for f in flags) if flags else _t('Standard')}")

        difficulty = _extract_difficulty(root)
        if difficulty and _show("difficulty"):
            lines.append(f"<EM4>{_t('Difficulty (1-7)')}:</EM4> {difficulty}")

        total_rep_xp = _extract_mission_xp(root, reputation_lookup)
        if total_rep_xp > 0 and _show("reputation"):
            lines.append(f"<EM4>{rep_xp_label}:</EM4> {total_rep_xp:,}")

        # Extract spawn/wave counts — bucketed Hostiles / Friendlies /
        # Objectives / Unknown rather than the pre-1.4.1 single-tally
        # Enemies + Non-hostiles. Empty buckets are dropped by the formatter.
        # #163: gated by per-field show_fields (Hostiles toggle). The contractgen
        # path gates this too (via _show("spawns")); pu_missions / entities
        # missions reach the table through here, so without the gate salvage
        # contracts kept showing hostiles after the user turned them off.
        # #165: when this desc key is shared by missions with conflicting
        # hostile spawns (every salvage contract shares one description, but
        # only the unlawful ones spawn hostiles), drop ONLY the Hostiles bucket
        # — a single body can't honestly show one count for both. The
        # consistent buckets (e.g. Friendlies "Salvageable Ships") still show.
        _ambiguous = loc_key in spawn_ambiguous_keys if spawn_ambiguous_keys else False
        if _show("spawns"):
            _chances = _spawn_chances(root.iter("MissionProperty"))
            _bd = _extract_spawn_counts(root, chances=_chances)
            if _ambiguous:
                _bd[SPAWN_HOSTILE] = {}
            if _SHIP_SPAWNS:
                # The ships replace the Hostiles and Friendlies counts;
                # objectives stay a count.
                _roster = _extract_spawn_roster(root, _SHIP_SPAWNS, chances=_chances)
                _blocks = [
                    (_header, tuple(g for g in _roster if g[0] == _bucket))
                    for _bucket, _header in _ROSTER_HEADERS
                    if not (_ambiguous and _bucket == SPAWN_HOSTILE)
                ]
                _pools = _ship_pools(g for _, _groups in _blocks for g in _groups)
                for _header, _groups in _blocks:
                    if _groups:
                        lines.extend(_roster_block(_header, _groups, pools=_pools))
                lines.extend(_ship_types_block(_pools))
                lines.extend(_format_spawn_lines({SPAWN_OBJECTIVE: _bd[SPAWN_OBJECTIVE]}))
            else:
                lines.extend(_format_spawn_lines(_bd))

        # Turret presence — groups visually with the other hostile-entity
        # tallies so a player sizing up the mission sees enemies + turrets
        # adjacently in the MISSION DETAILS block.
        turret_info = _extract_turret_info(root)
        if turret_info:
            lines.append(f"<EM4>{_t('Turrets')}:</EM4> {turret_info}")

        if _show("cooldown"):
            _cooldown = _extract_cooldown(root)
            if _cooldown is not None:
                lines.append(f"<EM4>{_t('Cooldown')}:</EM4> {_format_cooldown(_cooldown)}")

    except Exception:
        pass

    return "\\n".join(lines) if lines else ""


# Matches a leading CIG-baked size designator in an entity display name —
# "S0 Helix", "S00 Hofstede", "S1 …" etc. Mining heads and a handful of
# other entity classes carry the size as a prefix on the loc-name attribute
# itself (rather than in the description's Size: header field that
# `_component_name_tag` reads). When such a name appears in a blueprint
# reward list, the result sits next to entries the tagger DID classify
# (e.g. "Surveyor-Go [IND-S0-C]"), producing two different size-indicator
# conventions stacked together. Strip the prefix in blueprint-list output
# so the rendered list reads with one convention: bare name for items the
# tagger couldn't classify, "name [CLASS-Sx-grade]" for items it could.
# Anchor on word boundary so legitimate names starting with "S" + letters
# (Sasquatch, Slicer) aren't touched — the regex requires digits after S.
_CIG_SIZE_PREFIX_RE = re.compile(r"^S(\d+)\s+")
# Hardpoint sizes top out well under this. A larger leading "S<n> " is part of
# a product name (e.g. Gemini's "S71 Rifle"), not a size prefix, so it must not
# be stripped — doing so turned "S71 Rifle" into "Rifle" in blueprint lists.
_MAX_CIG_SIZE = 20


def _strip_cig_size_prefix(name: str) -> str:
    """Remove a leading CIG size prefix ('S0 ' / 'S00 ' / 'S1 ') from a display
    name. Only strips a plausible hardpoint size (<= _MAX_CIG_SIZE); a larger
    number is treated as part of the name (e.g. "S71 Rifle" is left intact)."""
    m = _CIG_SIZE_PREFIX_RE.match(name)
    if m and int(m.group(1)) <= _MAX_CIG_SIZE:
        return name[m.end():]
    return name


# Rank-tier markers in blueprint pool filenames. CIG names progression-
# gated pools with a `RankN` or `RankNtoM` suffix (e.g. bp_rewards_shubinrank0to1
# / shubinrank2to3 / shubinrank4). Surfacing those as a sub-section label
# in POTENTIAL BLUEPRINTS lets a player tell at a glance which rewards
# correspond to which reputation tier — without the label, three tiers
# get merged into one wall of items and it's ambiguous which actually
# rolls for the player's current rank.
#
# Two patterns to recognise:
#   `RankNtoM` → "Rank N–M"   (e.g. Rank0to1 → "Rank 0–1")
#   `RankN`    → "Rank N"     (e.g. Rank4    → "Rank 4")
# Case-insensitive because filenames are lowercased; `(?i)` covers both
# "rank0to1" (raw filename) and "Rank0to1" (if anyone passes a __ref-cased
# name). Non-matching pool names return empty string and the sub-section
# falls back to the system-only header it had before this feature.
_POOL_RANK_RANGE_RE  = re.compile(r"(?i)rank(\d+)to(\d+)")
_POOL_RANK_SINGLE_RE = re.compile(r"(?i)rank(\d+)(?!\d|to)")


def _pool_rank_label(pool_name: str) -> str:
    """Derive a human-readable rank-tier label from a blueprint pool's filename.

    Examples:
      "bp_rewards_shubinrank0to1"  → "Rank 0–1"
      "bp_rewards_shubinrank4"     → "Rank 4"
      "bp_rewards_shubinrank2to3"  → "Rank 2–3"
      "bp_rewards_headhuntersmercenaryshipregionc" → ""  (region, not rank)

    Returns empty string when no rank token matches — callers should
    treat that as "no label" and render the sub-section header without
    a rank suffix.
    """
    if not pool_name:
        return ""
    m = _POOL_RANK_RANGE_RE.search(pool_name)
    if m:
        return f"{_t('Rank')} {m.group(1)}–{m.group(2)}"  # en-dash
    m = _POOL_RANK_SINGLE_RE.search(pool_name)
    if m:
        return f"{_t('Rank')} {m.group(1)}"
    return ""


def _merge_blueprint_pool(
    mission_blueprints: dict, title_key: str, system_name: str,
    pool_key, pool_items: list, pool_label: str,
) -> None:
    """Merge *pool_items* into
    mission_blueprints[title_key][system_name][pool_key] = (pool_label, items),
    preserving order and de-duplicating across repeated calls for the same
    pool_key.

    *pool_key* is a hashable identity for whichever pool UUID(s) fed this
    call — a single UUID, or (from scan_contract_generators) a sorted tuple
    of every pool UUID one contract combined under the same pool_label.
    Keyed by pool identity, not pool_label alone (#360): two distinct
    blueprint pools for the same mission title/system (e.g. two different
    contract variants' randomized reward sets, neither rank-tiered) share
    the same empty pool_label, and merging on the label alone flattened
    both variants' items into one list with no way to tell which items
    came from which pool — reported as a mission's POTENTIAL BLUEPRINTS
    section showing unrelated item sets (armor + an unrelated weapon) as
    one undifferentiated block. Keying by pool identity keeps genuinely
    distinct pools apart while still merging pools a single contract
    always awards together (see the caller's per-contract grouping); the
    renderer's fingerprint-based grouping (see the POTENTIAL BLUEPRINTS
    section builder) then gives each distinct item set its own
    sub-heading, the same way it already does for rank tiers.
    """
    per_system = mission_blueprints.setdefault(title_key, {})
    per_pool = per_system.setdefault(system_name, {})
    _label, existing_items = per_pool.setdefault(pool_key, (pool_label, []))
    for item in pool_items:
        if item not in existing_items:
            existing_items.append(item)


# Manual label overrides for known multi-pool missions where CIG reuses the
# SAME description text across every variant (#360 follow-up), so there's
# no data-driven way to tell which pool belongs to which specific mission
# instance -- confirmed via a live report cross-referenced against SCMDB
# (a third-party mission database) for the "Additional Resources For
# Research" family: every variant (Irradiated Valakkar Pearl delivery,
# Yormandi Eye delivery, ...) shows the identical description key, so ALL
# their pools always render together no matter which one a player is
# actually looking at. Rather than pretend Smart Citizen can tell them
# apart, every instance shows every known pool, each labeled with what it's
# FOR -- a player who's seen this once can recognize "this is the Yormandi
# Eye set" regardless of which specific mission body it's rendering under.
# Keyed by the pool's own exact item set (order-independent) so no XML/UUID
# plumbing is needed -- just what's already visible in the rendered list.
# Add entries here as more ambiguous multi-pool missions are found; any
# pool not listed keeps the automatic "first item" naming below.
#
# ENGLISH ONLY, by construction, in both directions: the keys are English
# display names, and the values are English labels a maintainer wrote. A
# non-English run resolves item names from its own loc data, so the lookup
# cannot match -- and even if it did, it would inject English text into a
# translated mission body. _pool_label_override therefore skips the table
# entirely on a non-English run and logs that it did, rather than silently
# missing on every pool. Localizing the labels is separate, larger work;
# keying on pool UUIDs would make the lookup language-invariant but costs
# the "just paste what you see in the list" property that makes this table
# maintainable, and would not fix the labels themselves.
_BLUEPRINT_POOL_LABEL_OVERRIDES: dict[frozenset[str], str] = {
    frozenset({
        "P8-AR Rifle", "P8-AR Rifle Magazine (15 Cap)",
        "Palatino Arms", "Palatino Arms Moonfall",
        "Palatino Core", "Palatino Core Moonfall",
        "Palatino Helmet", "Palatino Helmet Moonfall",
        "Palatino Legs", "Palatino Legs Moonfall",
    }): "Yormandi Eyes",
    frozenset({
        'Prism "Bonedust" Laser Shotgun', 'Prism "Deep Sea" Laser Shotgun',
        'Prism "Firesteel" Laser Shotgun', "Prism Laser Shotgun",
        "Prism Laser Shotgun Battery (20 cap)", "Siebe Helmet",
        "Stirling Exploration Suit",
    }): "Irradiated Valakkar Pearls",
}

# Overlap threshold (fraction of the smaller set) for _warn_if_near_override_miss
# below -- deliberately conservative so unrelated pools that just happen to
# share a couple of item names (e.g. a common battery/magazine) don't trigger
# a false-positive warning on every generation run.
_OVERRIDE_DRIFT_OVERLAP_THRESHOLD = 0.7


def _pool_label_override(items, allow_overrides: bool) -> "str | None":
    """The manual label for this pool's exact item set, or None.

    Single entry point for both call sites below so the override lookup and
    its drift tripwire can't drift apart, and so the language gate is applied
    in one place rather than remembered twice.

    *allow_overrides* is False on a non-English run. The table is keyed on
    English item display names, and a non-English run resolves those names
    from its own language's loc data, so the lookup can never match: a German
    user silently got the auto "first item" naming instead of "Yormandi Eyes"
    with nothing to indicate the table had been consulted at all. The
    tripwire couldn't report it either, since fully translated names share
    zero items with the English set and so never reach the overlap
    threshold -- the one signal designed to catch a stale table stays quiet
    for exactly the case where it never had a chance. Skipping outright, and
    saying so once in the log, is honest where a silent miss was not.

    Note this is a real limitation, not a workaround: the labels themselves
    ("Yormandi Eyes") are maintainer-authored English strings, so matching on
    another language would still emit English text into a translated mission
    body. Making these labels properly localizable is a separate piece of
    work from making the lookup stop failing silently.
    """
    if not allow_overrides:
        return None
    key = frozenset(items)
    override = _BLUEPRINT_POOL_LABEL_OVERRIDES.get(key)
    if override is None:
        _warn_if_near_override_miss(key)
    return override


def _warn_if_near_override_miss(fp_items: frozenset[str]) -> None:
    """Log a warning if *fp_items* closely overlaps a known override's item
    set without exactly matching it.

    The override table (above) matches on exact item-set equality, so if
    CIG adds, removes, or renames an item in a pool it's tracking, the
    override silently stops applying with no error -- the section just
    reverts to auto-generated naming. That's a reasonable failure mode for
    an end user, but it leaves a maintainer with no signal that the table
    needs updating. This is a cheap heuristic tripwire for exactly that:
    if a pool shares most of its items with a known override but isn't an
    exact match, it's very likely the SAME pool having drifted rather than
    a coincidentally-similar unrelated one.
    """
    for override_items, label in _BLUEPRINT_POOL_LABEL_OVERRIDES.items():
        if fp_items == override_items:
            continue  # exact match -- handled by the normal override path
        overlap = fp_items & override_items
        if not overlap:
            continue
        smaller = min(len(fp_items), len(override_items))
        if smaller and len(overlap) / smaller >= _OVERRIDE_DRIFT_OVERLAP_THRESHOLD:
            logger.warning(
                f"Blueprint pool {sorted(fp_items)} closely resembles the "
                f"'{label}' override ({sorted(override_items)}) but isn't an "
                f"exact match -- CIG may have changed this pool's items; "
                f"check whether _BLUEPRINT_POOL_LABEL_OVERRIDES needs updating."
            )


def _build_blueprint_body_parts(unique_fps: dict,
                                allow_overrides: bool = True,
                                bullet_names: "dict[str, str] | None" = None,
                                named_regions: "set | None" = None) -> list[str]:
    """Render a mission's blueprint-pool fingerprints into POTENTIAL
    BLUEPRINTS body text blocks, one per distinct item set.

    *unique_fps* maps a fingerprint (tuple of item names) to the list of
    (system_name, pool_label) keys that produced it -- built by the caller
    from mission_blueprints[title_key], after narrowing to the systems the
    specific description body being rendered actually covers.

    A single fingerprint renders as a bare bullet list (no header) unless
    it carries a rank label or a manual override (see
    ``_BLUEPRINT_POOL_LABEL_OVERRIDES``), matching the pre-#360 shape for
    ordinary single-pool missions. Multiple fingerprints each get a
    ``<EM4>[System, Label]</EM4>`` header -- and when two fingerprints would
    otherwise produce the IDENTICAL header text (same system, both
    unlabeled -- e.g. two contract variants of the same research mission
    with different, non-rank-tiered reward pools, see #360), the header is
    disambiguated with the fingerprint's OWN first item name (e.g.
    ``[Rayari_ResourceGathering, P8-AR Rifle Set]`` vs
    ``[Rayari_ResourceGathering, Prism Laser Shotgun Set]``) rather than an
    opaque positional counter -- a player scanning just the headers can then
    tell which section is which without reading every bullet first. Live
    report: a Rayari research mission's blueprint list originally showed
    ``[Rayari_ResourceGathering]`` twice with nothing distinguishing which
    items belonged to which; a follow-up report noted that numbering them
    "Reward Set 1" / "Reward Set 2" fixed the duplicate-header confusion
    but still didn't tell a player what each set actually contained -- and
    that the item-based naming above still didn't, since the two sets are
    really "which mission variant awards this" rather than "what's in the
    box." A manual override table lets a maintainer say that directly for
    missions where it's been worked out. On the rare chance two colliding
    (non-overridden) sets also share the same first item, a numeric suffix
    is appended as a last-resort tiebreaker so headers are always at least
    visually distinct.

    *bullet_names* maps a bare item name to the text its bullet shows (the
    armor weight tag, #492, see armor_bullet_names). It is applied only when
    a bullet line is written, so the overrides, the drift check, the "Set"
    headers and the ordering all keep reading bare names. Without it the
    output is unchanged.

    A header names its systems as _place_names does (``[Pyro Regions A,
    B]``), and *named_regions*, when given, gets the regions the written
    headers name, for _regions_block.
    """
    shown = bullet_names or {}

    def _bullets(names) -> str:
        return "\\n".join(f"- {shown.get(name, name)}" for name in names)

    def _systems_text(systems) -> str:
        if named_regions is not None:
            named_regions.update(key for key in map(_region_key, systems) if key)
        return _place_names(systems)

    if len(unique_fps) == 1:
        items = list(next(iter(unique_fps)))
        only_keys = next(iter(unique_fps.values()))
        override = _pool_label_override(items, allow_overrides)
        if override is not None:
            return [f"<EM4>[{override}]</EM4>\\n" + _bullets(items)]
        only_labels = sorted({l for _, l in only_keys if l})
        if only_labels:
            only_systems = sorted({s for s, _ in only_keys})
            header = f"{_systems_text(only_systems)}, {', '.join(only_labels)}"
            return [f"<EM4>[{header}]</EM4>\\n" + _bullets(items)]
        return [_bullets(items)]

    header_entries = []
    for fp, keys in unique_fps.items():
        override = _pool_label_override(fp, allow_overrides)
        if override is not None:
            header_entries.append((override, fp, keys))
            continue
        systems = sorted({s for s, _ in keys})
        labels = sorted({l for _, l in keys if l})
        sys_str = _systems_text(systems)
        header = f"{sys_str}, {', '.join(labels)}" if labels else sys_str
        header_entries.append((header, fp, keys))
    # Sort by (system/label keys, header text, fingerprint): the keys
    # dimension groups naturally-distinct sections (different system or
    # rank label) in a stable order as before; the header-text tiebreak
    # resolves ties where the header ALREADY differs -- e.g. two
    # override-labeled pools sharing the same (system, label) because CIG
    # reuses one description across every variant, see #360 -- by the
    # label a maintainer actually gave the pool; and the fingerprint
    # tiebreak (each pool's own item tuple, content-based and so already
    # deterministic) covers the remaining case where the header ALSO ties
    # (e.g. two same-system unlabeled pools before Pass 1 below has told
    # them apart). Previously this whole ordering fell back to
    # filesystem/dict-insertion order once system+label tied, which could
    # vary e.g. the [Yormandi Eyes] vs [Irradiated Valakkar Pearls]
    # section order across regenerations depending on which contract XML
    # the scanner happened to reach first.
    header_entries.sort(key=lambda entry: (sorted(entry[2]), entry[0], entry[1]))
    header_entries = [(header, fp) for header, fp, _keys in header_entries]
    header_counts: dict[str, int] = {}
    for header, _fp in header_entries:
        header_counts[header] = header_counts.get(header, 0) + 1

    # Pass 1: disambiguate colliding headers by naming each after its own
    # first item, instead of a meaningless positional counter. Overridden
    # headers are (in practice) unique already, so they naturally skip this.
    named_entries = []
    for header, fp in header_entries:
        if header_counts[header] > 1:
            representative = fp[0] if fp else "Unknown"
            header = f"{header}, " + _t("{item} Set", item=representative)
        named_entries.append((header, fp))

    # Pass 2: safety net for the rare case where two colliding sets happen
    # to share the same first item too -- the item-based naming above
    # would otherwise collide right back into the exact problem it fixes.
    named_counts: dict[str, int] = {}
    for header, _fp in named_entries:
        named_counts[header] = named_counts.get(header, 0) + 1
    seen_counts: dict[str, int] = {}
    body_parts: list[str] = []
    for header, fp in named_entries:
        if named_counts[header] > 1:
            seen_counts[header] = seen_counts.get(header, 0) + 1
            header = f"{header} ({seen_counts[header]})"
        body_parts.append(f"<EM4>[{header}]</EM4>\\n" + _bullets(fp))
    return body_parts


# Fuel nozzles hit the filename-fallback tier (#281): their entityClass UUID
# doesn't resolve in entity_names, and entity_names_by_filename also misses
# for reasons CIG's own data doesn't make obvious, so every fuel nozzle
# reward fell all the way through to _name_from_blueprint_filename's
# title-cased slug -- visible in-game as "Nozzle Fuelgiver Grin Nozzlefast"
# etc. in a mission's POTENTIAL BLUEPRINTS list instead of the real
# manufacturer name. Confirmed via a live "URGENT REFUEL REQUEST" mission
# body listing all 8 variants this way. Keyed by the exact fallback string
# this function produces (title-cased, space-separated) so it's a pure
# post-processing correction with no effect on any other blueprint type.
_BLUEPRINT_FILENAME_FALLBACK_ALIASES = {
    "Nozzle Fuelgiver Grin Nozzlefast": "Norfield",
    "Nozzle Fuelgiver Grin Nozzlesecure": "Marlin",
    "Nozzle Fuelgiver Grin Nozzleveryfast": "Lindstrom",
    "Nozzle Fuelgiver Grin Nozzleverysecure": "Harkin",
    "Nozzle Fuelgiver Misc Nozzlestandard": "RN-7s",
    "Nozzle Fuelgiver Shin Nozzleexpensivefast": "Bendix",
    "Nozzle Fuelgiver Shin Nozzleexpensivesecure": "Torrez",
    "Nozzle Fuelgiver Shin Nozzlemostexpensive": "Ezra",
}


def _name_from_blueprint_filename(bp_xml: Path) -> str:
    """Best-effort fallback display name from a blueprint XML's filename.

    Used when the blueprint's entityClass UUID isn't resolvable in the
    entity_names lookup (CIG sometimes ships blueprint references ahead
    of the entity definitions in PTU patches). The result isn't pretty
    but it's recognisable enough for users to know what reward category
    a mission pays — much better than dropping the whole BP tag.

    Examples:
        bp_craft_nozzle_fuelgiver_grin_nozzlefast.xml
            → "Norfield" (known alias — see _BLUEPRINT_FILENAME_FALLBACK_ALIASES)
        bp_craft_salvage_modifier_scraper_large.xml
            → "Salvage Modifier Scraper Large"
        bp_rewards_eckhartsecuritykillnpcboss.xml
            → "Eckhartsecuritykillnpcboss"
    """
    stem, _matched = strip_raw_blueprint_filename_prefix(bp_xml.stem)
    # Replace separators with spaces and title-case.
    fallback = stem.replace("_", " ").replace("-", " ").title()
    return _BLUEPRINT_FILENAME_FALLBACK_ALIASES.get(fallback, fallback)


def build_blueprint_pool_lookup(
    pool_dir: Path,
    bp_dir: Path,
    entity_names: dict[str, str],
    entity_names_by_filename: dict[str, str] | None = None,
    entity_name_tags: dict[str, str] | None = None,
    name_tag_placement: str = "prepend",
    name_fallback_tags: dict[str, str] | None = None,
    forge_dir: Path | None = None,
) -> tuple[dict[str, list[str]], dict[str, str]]:
    """Build mapping of blueprint pool UUID → list of craftable item display names.

    Resolution chain for each blueprint:
      1. Look up the blueprint's `entityClass` UUID in `entity_names`
         (first-class path; works for the bulk of items in stable patches).
      2. If 1 misses (CIG WIP — blueprint references an entityClass UUID
         that isn't __ref'd anywhere yet), look up the blueprint XML's
         filename stem (minus `bp_craft_` prefix) in
         `entity_names_by_filename`. CIG's authored layout puts the
         entity XML in `entities/scitem/...` with the same stem; the
         entity's localized Name attribute resolves cleanly even if the
         UUID linkage is broken. This recovers real product names like
         "Norfield" or "Harkin" instead of falling all the way through
         to filename-derived placeholders.
      3. If 2 also misses, derive a name from the blueprint XML's filename
         (`Nozzle Fuelgiver Grin Nozzlefast`-style — recognisable but
         not pretty). Set as a backstop so the BP tag still fires.

    When ``entity_name_tags`` is supplied AND the tier-1 (UUID) match
    hits, the matching ``[CLASS-Sx-grade]`` tag is woven into the
    display name — mirroring the tag the components pipeline writes
    onto stock component titles. ``name_tag_placement`` controls
    which side the tag lands on ("prepend" / "append") and is
    expected to match the components Tag Builder's placement so the
    POTENTIAL BLUEPRINTS list stays visually consistent with the
    component names on the strings tab. Tier-2 / tier-3 fallbacks
    intentionally skip the tag: the tag dict is keyed by entityClass
    UUID, which is exactly the linkage that's missing in those code
    paths, so there's nothing to look up. FPS gear / weapons / ships
    never get a tag entry, so they pass through bare even on a UUID hit.
    Armor weight tags (#492) are not added here: _run_gen_missions applies
    them when the bullets are written (armor_bullet_names), so nothing this
    function returns, and nothing pickled from it, carries an armor tag.

    Args:
        pool_dir: Directory containing BlueprintPoolRecord XMLs.
        bp_dir: Directory containing CraftingBlueprintRecord XMLs.
        entity_names: UUID → display name (built from entities/scitem/).
        entity_names_by_filename: filename-stem → display name (same
            source). Optional — without it the resolver skips path 2.
        entity_name_tags: UUID → ``[CLASS-Sx-grade]`` tag. Optional —
            without it items render without the inline component tag.
        name_tag_placement: "prepend" (tag before the name, the
            default) or "append" (tag after). Mirrors the components
            Tag Builder placement so the blueprint list reads the
            same way as the strings tab.
        forge_dir: the DataForge cache. When given, the XML walk
            (:func:`_blueprint_pool_facts`, which takes no names, tags or
            config) is cached there per DataForge build as the
            ``blueprint_pools`` pickle, and only the names below are worked
            out per run, so a Tag Builder change or the annotate toggle no
            longer re-parses the pool and blueprint XMLs (#522).

    Returns:
        Tuple of:
          - pool_items: ``{pool __ref UUID: sorted list of item display names}``
          - pool_names: ``{pool __ref UUID: filename stem}``. The stem is the
            CIG-authored filename minus the ``bp_rewards_`` / ``bp_`` prefix
            (e.g. ``shubinrank0to1``). Downstream uses this to derive
            sub-section labels via ``_pool_rank_label`` so the rendered
            POTENTIAL BLUEPRINTS block can show ``[Stanton, Rank 0–1]``
            headers without re-reading the pool XMLs. Empty for any pool
            that didn't produce items (kept in lockstep with ``pool_items``).
    """
    entity_names_by_filename = entity_names_by_filename or {}
    entity_name_tags = entity_name_tags or {}
    name_fallback_tags = name_fallback_tags or {}
    if not pool_dir.exists() or not bp_dir.exists():
        return {}, {}

    def _builder() -> list:
        return _blueprint_pool_facts(pool_dir, bp_dir)

    pools = (
        _cached_lookup(forge_dir, "blueprint_pools", _builder)
        if forge_dir is not None
        else _builder()
    )

    # Build pool UUID → item names AND pool UUID → filename stem.
    pool_items: dict[str, list[str]] = {}
    pool_names: dict[str, str] = {}
    for pool_uuid, pool_stem, rewards in pools:
        names = []
        for entity_ref, entity_stem, filename_fallback in rewards:
            # Tier 1: UUID match (best — gives the localized
            # display name from the entity's Localization Name
            # attribute, e.g. "Norfield" / "Harkin" / "RN-7s").
            if entity_ref in entity_names:
                name = _strip_cig_size_prefix(entity_names[entity_ref])
            # Tier 2: filename-stem match. Recovers real product
            # names when CIG ships the blueprint ahead of the
            # entity-UUID linkage (PTU 4.8 fuel-nozzle pattern).
            elif entity_stem in entity_names_by_filename:
                name = _strip_cig_size_prefix(entity_names_by_filename[entity_stem])
            # Tier 3: filename-derived placeholder (falls back to a
            # known-alias correction for fuel nozzles, #281). Ugly
            # but ensures the BP tag still surfaces.
            else:
                name = filename_fallback
            # Mirror the components-pipeline annotation: ship
            # components get an inline [CLASS-Sx-grade] tag (e.g.
            # "Norfield [MIL-S1-A]"); bare-type components (fuel
            # nozzles) get a Type-only tag (e.g.
            # "[FN] Bendix"). Applied regardless of which tier
            # supplied `name` — entity_name_tags is keyed by the
            # entity's own __ref, built from its Description alone,
            # so it can outlive a tier-1/2 name miss.
            #
            # name_fallback_tags is the second chance for items
            # whose entity XML isn't UUID-linked to the blueprint
            # AT ALL (fuel nozzles — the same broken linkage behind
            # #281's garbled names): keyed by display name and
            # derived purely from base.ini Name/Desc pairs (see
            # bare_type_name_tag_lookup), it's the exact loc-only
            # derivation that already tags these items in the
            # String Editor, so the mission text finally matches
            # what the app shows.
            tag = entity_name_tags.get(entity_ref) or name_fallback_tags.get(name)
            if tag:
                name = join_tag(name, tag, name_tag_placement)
            if name and name not in names:
                names.append(name)
        if names:
            pool_items[pool_uuid] = sorted(names)
            pool_names[pool_uuid] = pool_stem

    logger.info(f"Blueprint pool lookup: {len(pool_items)} pools with items")
    return pool_items, pool_names


def _blueprint_pool_facts(pool_dir: Path, bp_dir: Path) -> list:
    """The XML half of :func:`build_blueprint_pool_lookup`, with no names,
    tags or config, so it can be cached per DataForge build (#522).

    Returns ``[(pool __ref UUID, pool filename stem, rewards), ...]`` in
    file order, one entry per pool record with a __ref, where *rewards* is
    ``[(entityClass UUID, blueprint entity stem, filename fallback name),
    ...]`` for each BlueprintReward whose blueprintRecord resolves, in
    document order. Builtins only, so the pickle loads under any module
    name. The stem drops the ``bp_rewards_`` / ``bp_`` prefix and is
    lowercased (rank-label parsing is case-insensitive and CIG's filenames
    already are).
    """
    # Index all blueprint files by __ref UUID → (entityClass UUID,
    # entity-stem-for-filename-lookup, filename-derived backstop name).
    # The resolver tries entity_names[uuid] first, then
    # entity_names_by_filename[stem-without-bp_craft_], then the
    # filename-derived string as a last resort.
    bp_entity: dict[str, tuple[str, str, str]] = {}
    for xml_file in open_ahead(list(bp_dir.rglob("*.xml"))):
        try:
            root = _parse_xml_file(xml_file)
            ref = root.get("__ref", "")
            if not ref:
                continue
            entity_class = ""
            for elem in root.iter():
                if _poly_type(elem) == "CraftingProcess_Creation":
                    entity_class = elem.get("entityClass", "")
                    break
            # Derive the entity-stem from the bp filename for the
            # filename-fallback lookup. CIG's convention is
            # `bp_craft_<stem>.xml` for the blueprint and `<stem>.xml`
            # for the entity (e.g. bp_craft_nozzle_fuelgiver_grin_nozzlefast
            # ↔ nozzle_fuelgiver_grin_nozzlefast).
            stem = xml_file.stem
            for prefix in ("bp_craft_", "bp_rewards_", "bp_"):
                if stem.startswith(prefix):
                    stem = stem[len(prefix):]
                    break
            bp_entity[ref] = (entity_class, stem.lower(), _name_from_blueprint_filename(xml_file))
        except ET.ParseError:
            continue

    pools: list[tuple[str, str, list[tuple[str, str, str]]]] = []
    for xml_file in open_ahead(list(pool_dir.rglob("*.xml"))):
        try:
            root = _parse_xml_file(xml_file)
            pool_uuid = root.get("__ref", "")
            if not pool_uuid:
                continue
            rewards = []
            for elem in root.iter("BlueprintReward"):
                bp_ref = elem.get("blueprintRecord", "")
                if bp_ref and bp_ref in bp_entity:
                    rewards.append(bp_entity[bp_ref])
            stem = xml_file.stem.lower()
            for prefix in ("bp_rewards_", "bp_"):
                if stem.startswith(prefix):
                    stem = stem[len(prefix):]
                    break
            pools.append((pool_uuid, stem, rewards))
        except ET.ParseError:
            continue
    return pools


def _build_template_lookup(
    templates_dir: Path,
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
    properties: dict | None = None,
) -> dict[str, tuple[str, str]]:
    """Build mapping of contract template UUID → (title_loc_key, desc_loc_key).

    Some contracts don't have inline ContractStringParam elements and instead
    inherit title/description from their template via LocID elements.

    *properties*, when given, gets every template's ``contractProperties``
    element by UUID, titled or not, which a contract's own properties are
    merged over (_merged_properties).
    """
    lookup: dict[str, tuple[str, str]] = {}
    if not templates_dir.exists():
        return lookup

    _files = (
        _index_rglob(xml_path_index, templates_dir, records_dir)
        if xml_path_index is not None and records_dir is not None
        else templates_dir.rglob("*.xml")
    )
    for xml_file in open_ahead(_files):
        try:
            root = _parse_xml_file(xml_file)
            ref = root.get("__ref", "")
            if not ref:
                continue
            if properties is not None:
                template_props = root.find("contractProperties")
                if template_props is not None:
                    properties[ref] = template_props
            title_key = ""
            desc_key = ""
            for lid in root.findall(".//LocID"):
                val = lid.get("value", "")
                if not val or not val.startswith("@") or "LOC_EMPTY" in val or "UNINITIALIZED" in val:
                    continue
                key = val.lstrip("@")
                if "_title" in key.lower() and not title_key:
                    title_key = key
                elif "_desc" in key.lower() and not desc_key:
                    desc_key = key
            if title_key:
                lookup[ref] = (title_key, desc_key)
        except ET.ParseError:
            continue

    logger.info(f"Contract template lookup: {len(lookup)} templates with titles")
    return lookup


# Per-ore base "RS" (resource signature) values. The curated table and its
# sourcing live in src/utils/mining_signatures.py, shared with the Smart
# Citizen Overlay's scan decoder. Two consumers here:
#   - Recco Battaglia's Scan/Mining contracts (4.9+, "Battaglia_RPT_Scan_*" /
#     "Battaglia_RPT_ScanMine_*" title keys), each targeting 1-3 specific
#     mineable ores via sibling MissionProperty overrides with
#     extendedTextToken="ResourceType"/"ResourceType2"/"ResourceType3"
#     pointing at a "mineabletype_primary_<ore>" loc key.
#   - The "Mining Fundamentals #2: Where to Mine" journal entry (see
#     enhancements_journal's per-mineral block builder), which shows every
#     ore's base RS next to its mining locations.
# Not every ore in either consumer has a known value; unmatched ores are
# simply left without an RS line/tag (see each consumer for its own
# unmatched-key handling). MINEABLE_RS_VALUES is imported with the other
# src/ names near the top of this file, as is _MINING_COMPENDIUM_ORE_ALIASES:
# the Mining Compendium journal's own prose spells a couple of ore names
# differently from their DataForge loc-key spelling (a CIG typo, not a
# transcription error here), "Savrilium" (single L) vs the canonical
# mineabletype_primary_savrillium, and that map takes the journal's
# lowercased spelling to the MINEABLE_RS_VALUES key so the lookup still
# matches.

# RS value PROGRESSIONS as scanned stack size scales (the in-game Mining
# Compendium "signature strength" chart), for the mission-DETAILS "Resource
# Signatures:" breakdown (#331) -- distinct from MINEABLE_RS_VALUES' single
# flat number, which only feeds the mission-TITLE [RS ####] tag and the
# ore-name annotation. Built from ORE_SIGNATURES' base and largest cluster
# size, the same caps the SCO scan decoder uses, so the two can't disagree.
MINEABLE_RS_VALUE_STEPS: dict[str, tuple[int, ...]] = {
    ore: tuple(base * n for n in range(1, max_count + 1))
    for ore, (base, max_count) in ORE_SIGNATURES.items()
}


def _rs_value_steps(ore: str) -> tuple[int, ...]:
    """Full RS value progression for ``ore`` (see MINEABLE_RS_VALUE_STEPS),
    or ``()`` when the table doesn't know this ore."""
    return MINEABLE_RS_VALUE_STEPS.get(ore, ())


def _format_rs_details_lines(ores: list[str], loc: dict) -> list[str]:
    """Render the mission-DETAILS "Resource Signatures" breakdown for the
    ores a Battaglia scan/mining contract targets: a header line followed by
    one "<EM4>Ore</EM4>: v1 - v2 - ..." line per ore (only the ores this
    specific contract asks for, in ResourceType/ResourceType2/ResourceType3
    order), using each ore's full RS value progression. An ore with no known
    value in either RS table is silently dropped (mirrors _format_rs_tag);
    the whole block is omitted (``[]``) when none of the contract's ores
    resolve. Gated by the "Show Resource Signatures" Mission Detail Fields
    checkbox (#331), independent of the ore-name annotation toggle below."""
    lines: list[str] = []
    for ore in ores:
        steps = _rs_value_steps(ore)
        if not steps:
            continue
        label = loc.get(f"mineabletype_primary_{ore}", ore.title())
        lines.append(f"<EM4>{label}</EM4>: {' - '.join(str(v) for v in steps)}")
    if not lines:
        return []
    return [f"<EM4>{_t('Resource Signatures')}:</EM4>"] + lines


def _build_mineable_rs_name_overrides(loc: dict) -> dict[str, str]:
    """Override every mineable ore's own ``mineabletype_primary_<ore>``
    display-name loc key to append ``" (RS ####)"`` (the flat value from
    MINEABLE_RS_VALUES). CIG's Battaglia Work Brief prose, the in-game Primary
    Objectives panel, and the mission tracker in the top-right of the HUD all
    render the ore name via a runtime ``~mission(MineableType)`` token that
    resolves straight through this exact loc key -- the literal ore name
    never appears as static text in any mission desc for us to
    find-and-annotate (confirmed against real generated output: the desc
    string is literally ``"...locate ~mission(Resources)
    ~mission(MineableType)..."``). Patching the name at its source here is
    what makes the RS value show up everywhere the game displays that ore's
    name, not just the mission TITLE tag or the DETAILS "Resource
    Signatures:" breakdown block.

    Gated by its own "Show Resource Signatures (RS) next to ore names"
    Localization Enhancements checkbox (#331), independent of the "Resource
    Signatures" Mission Detail Fields checkbox above -- a user can show the
    flat name annotation without the fuller DETAILS block, or vice versa.
    Originally shipped bundled with the DETAILS block under one toggle, then
    pulled entirely as "too broad an effect... for what it bought" (touches
    every place the game renders that ore's name, not just Battaglia
    missions); revived as its own independent toggle (default on) after
    users asked for the mission-tracker case specifically (#331)."""
    out: dict[str, str] = {}
    for ore, value in MINEABLE_RS_VALUES.items():
        key = f"mineabletype_primary_{ore}"
        display = loc.get(key)
        if not display:
            continue
        out[key] = f"{display} (RS {value})"
    return out


_BATTAGLIA_SCAN_TITLE_PREFIXES = ("Battaglia_RPT_Scan_", "Battaglia_RPT_ScanMine_")
_RESOURCE_TYPE_TOKEN_RE = re.compile(r"ResourceType[0-9]*")


def _battaglia_contract_mineable_ores(contract: ET.Element) -> list[str]:
    """Return the ore keys (e.g. ``"aluminium"``) a Battaglia scan/mining
    contract targets, in ResourceType/ResourceType2/ResourceType3 order,
    de-duplicated but order-preserving.
    """
    ores: list[str] = []
    for prop in contract.findall(".//propertyOverrides/MissionProperty"):
        token = prop.get("extendedTextToken", "")
        if not _RESOURCE_TYPE_TOKEN_RE.fullmatch(token):
            continue
        opt = prop.find(".//MissionPropertyValueOption_StringHash")
        if opt is None:
            continue
        text_id = opt.get("textId", "")
        if not text_id.startswith("@mineabletype_primary_"):
            continue
        ore = text_id[len("@mineabletype_primary_"):]
        if ore not in ores:
            ores.append(ore)
    return ores


def _format_rs_tag(ores: list[str]) -> str:
    """Render ``["aluminium", "iron"]`` as ``"[RS 4285/4270]"``, or ``""``
    when no ore in the list has a known RS value."""
    unknown = [o for o in ores if o not in MINEABLE_RS_VALUES]
    if unknown:
        # MINEABLE_RS_VALUES is a curated table (see its docstring), not
        # derived from DataForge — a CIG data bump can add an ore this table
        # doesn't know about. Silently dropping it would otherwise show a
        # title with fewer RS values than ores and nobody would notice.
        logger.info(f"Battaglia RS tag: unmatched ore key(s) {unknown} (no curated RS value)")
    values = [str(MINEABLE_RS_VALUES[o]) for o in ores if o in MINEABLE_RS_VALUES]
    if not values:
        return ""
    return f"[RS {'/'.join(values)}]"


def _battaglia_mineable_rs_in(
    root: ET.Element,
    template_lookup: dict[str, tuple[str, str]],
    title_tags: dict[str, str],
    desc_ores: dict[str, list[str]],
) -> None:
    """Add one contractgen file's Recco Battaglia Scan/ScanMine mission
    contracts (see :data:`MINEABLE_RS_VALUES`) to *title_tags*
    (``title_key -> "[RS ####[/####...]]"``, for the mission TITLE) and
    *desc_ores* (``desc_key -> ["aluminium", "iron", ...]``, raw ore keys,
    order-preserved, for the mission DETAILS body). Every contract variant
    sharing a title (or a desc) targets the same ore set (confirmed against
    the PTU 4.9 data), so the first variant found for either key wins.

    The desc mapping is what lets the RS value(s) also land in the mission's
    own DETAILS body (the "objective" text a player actually reads in the
    Contract Manager) as a per-ore breakdown, not just the single flattened
    title tag -- see ``_format_rs_details_lines``, which turns this raw ore
    list into the actual "Resource Signatures:" block using each ore's full
    value progression from :data:`MINEABLE_RS_VALUE_STEPS` (#331).

    *template_lookup* is :func:`_build_template_lookup` of the sibling
    contracttemplates folder. _run_gen_missions runs this on each root of
    the contractgen parse it shares with scan_contract_generators, in file
    order (#522: it used to be a separate walk of its own).
    """
    for contract in root.findall(".//CareerContract") + root.findall(".//Contract"):
        title_param = contract.find(".//ContractStringParam[@param='Title']")
        if title_param is None:
            continue
        title_key = title_param.get("value", "").lstrip("@")
        if not title_key.startswith(_BATTAGLIA_SCAN_TITLE_PREFIXES):
            continue
        desc_param = contract.find(".//ContractStringParam[@param='Description']")
        desc_key = desc_param.get("value", "").lstrip("@") if desc_param is not None else ""
        # Mirror scan_contract_generators' desc_key resolution: some Battaglia
        # scan/mining contracts carry no inline Description ContractStringParam
        # and inherit it from a shared body template instead (referenced by the
        # contract's "template" UUID attribute). Skipping this fallback silently
        # dropped every such contract's desc_key here, so neither the DETAILS
        # "Resource Signatures:" block nor the inline "(RS ####)" annotation
        # ever appeared even though the mission-TITLE tag (title_key is always
        # inline for these contracts) worked fine.
        if not desc_key:
            tmpl_uuid = contract.get("template", "")
            if tmpl_uuid and tmpl_uuid in template_lookup:
                _tmpl_title, tmpl_desc = template_lookup[tmpl_uuid]
                desc_key = tmpl_desc
        if desc_key in _SENTINEL_LOC_KEYS:
            desc_key = ""
        need_title = title_key not in title_tags
        need_desc = bool(desc_key) and desc_key not in desc_ores
        if not need_title and not need_desc:
            continue
        ores = _battaglia_contract_mineable_ores(contract)
        if need_title:
            tag = _format_rs_tag(ores)
            if tag:
                title_tags[title_key] = tag
        if need_desc and any(_rs_value_steps(o) for o in ores):
            desc_ores[desc_key] = ores


# A standing rank's displayName loc key encodes its reputation TRACK as the
# token right after the RepStanding_/RepScope_ prefix (e.g.
# "RepStanding_Security_Rank0" -> "Security", "RepScope_Contractor_Rank3"
# -> "Contractor") — see _build_standings / issue #161.
_REP_TRACK_PREFIX_RE = re.compile(r"^Rep(?:Standing|Scope)_([A-Za-z]+)_")


def _variant_label_short(debug_name: str) -> str:
    """Extract a short, human-readable variant label from a contract debugName.

    Strips common family prefixes (Bounty Hunters Guild career / bounties /
    elimination) so the region or distinguishing token becomes the label:
      BountyHuntersGuild_Bounties_Nyx_Career     → Nyx
      BountyHuntersGuild_Bounty_Stanton_Easy     → Stanton
      BountyHuntersGuild_PAF_EliminateSpecific   → PAF
      BountyHuntersGuild_FPS_Nyx                 → FPS
    Falls back to the final underscore-separated token when no known family
    prefix matches, preserving the previous behavior for unfamiliar contracts.
    """
    if not debug_name:
        return ""
    for prefix in (
        "BountyHuntersGuild_Bounties_",
        "BountyHuntersGuild_Bounty_",
        "BountyHuntersGuild_",
    ):
        if debug_name.startswith(prefix):
            tail = debug_name[len(prefix):]
            return tail.split("_", 1)[0]
    return debug_name.rsplit("_", 1)[-1]


# The folders under reputation/rewards whose records say how much reputation a
# mission gives. Star Citizen 5.0.0 keeps the amounts of its career board
# missions in the last two, one for the mission's faction and one for its guild.
# Each must be in pak_extractor.DATAFORGE_KEEP_SUBPATHS.
REPUTATION_REWARD_FOLDERS = (
    "missionrewards_reputation",
    "factionreprewardvalues",
    "guildreprewardvalues",
)

# The reputationScope of every guild's reputation. A mission that gives both
# lists the guild's first as a rule, so only the scope tells it from the
# faction's: a few give a guild an amount from the faction folder. The scope
# records (reputation/scopes, scopeName "Guild") say it when the cache has
# them; this is the 5.0.0 value, for a cache extracted before they were kept.
_GUILD_REPUTATION_SCOPE = "2388f501-10f0-4d99-87be-1d949fd62236"
# The mission giver's affinity scope (scopeName "Affinity"), kept the same way.
_AFFINITY_REPUTATION_SCOPE = "f340b011-c40c-4229-b9c1-ce6a3eb1df77"


class ReputationScopes(NamedTuple):
    """What the reputation scope records (``reputation/scopes``) tell the
    contract scan (#822).

    * guild: the scopes named ``Guild``, whose amount is the guild's.
    * affinity: the scopes named ``Affinity``, the mission giver's own
      reputation. A contract that gives it beside its faction reputation
      showed it, listed first, for the faction's (a Citizens for Prosperity
      repair job showed 100 where it gives 400); a contract that gives only
      affinity (Klescher's, Miles Eckhart's) shows it.
    * standing_scope: each standing's scope, from the scopes' standing maps,
      so a contract's amount is the one in the scope its rank belongs to.
    """
    guild: frozenset = frozenset({_GUILD_REPUTATION_SCOPE})
    affinity: frozenset = frozenset({_AFFINITY_REPUTATION_SCOPE})
    standing_scope: dict = {}


def read_reputation_scopes(scopes_dir: Path) -> ReputationScopes:
    """Read the scope records under *scopes_dir*. A cache without them (one
    extracted before 5.0.0's fix kept the folder) gives the defaults: the
    5.0.0 guild and affinity scopes, and no standing map."""
    guild: set[str] = set()
    affinity: set[str] = set()
    standing_scope: dict[str, str] = {}
    if scopes_dir.is_dir():
        for xml_file in open_ahead(sorted(scopes_dir.rglob("*.xml"))):
            try:
                root = ET.parse(str(xml_file)).getroot()
            except ET.ParseError:
                continue
            ref = root.get("__ref")
            if not ref:
                continue
            name = root.get("scopeName", "")
            if name == "Guild":
                guild.add(ref)
            elif name == "Affinity":
                affinity.add(ref)
            for standing in root.findall("./standingMap/standings/Reference"):
                standing_scope.setdefault(standing.get("value", ""), ref)
    return ReputationScopes(
        guild=frozenset(guild) or frozenset({_GUILD_REPUTATION_SCOPE}),
        affinity=frozenset(affinity) or frozenset({_AFFINITY_REPUTATION_SCOPE}),
        standing_scope=standing_scope,
    )


def _paid_on_success(result: ET.Element) -> bool:
    """Whether a contract result is given when the contract succeeds: the
    first of its ``missionResults`` flags, or always when it has none. A
    result with every flag off is never given (ten Citizens for Prosperity
    and Headhunters jobs list affinity that way), and one given only on
    another outcome is no success reward."""
    first = result.find("./missionResults/Bool")
    return first is None or first.get("value") == "1"


def _contract_reputation(contract: ET.Element, reputation_lookup: dict[str, int],
                         scopes: ReputationScopes) -> tuple[int, int, int]:
    """``(success, failure, guild)`` reputation of one contract.

    Success is what the contract gives on success in its faction scope: the
    scope its rank (``minStanding``) belongs to when the scope records say
    it and the contract gives in it, else the first scope it gives in that
    is neither a guild's nor affinity, and affinity only when it gives
    nothing else. Every amount it gives there counts, as
    _extract_mission_xp counts a pu_missions record's primary scope (some
    contracts give two, 200 and 50). Failure is its first loss outside the
    guild scopes, affinity's only when it loses nothing else; guild is what
    it gives on success in a guild scope."""
    gains: list[tuple[str, int]] = []
    affinity_gains: list[tuple[str, int]] = []
    failure = affinity_failure = guild = 0
    for result in contract.findall(".//ContractResult_LegacyReputation"):
        amount = result.find("contractResultReputationAmounts")
        if amount is None:
            continue
        value = reputation_lookup.get(amount.get("reward") or "")
        if not value:
            continue
        scope = amount.get("reputationScope") or ""
        if scope in scopes.guild:
            if value > 0 and _paid_on_success(result):
                guild += value
            continue
        affinity = scope in scopes.affinity
        if value < 0:
            if affinity:
                affinity_failure = affinity_failure or value
            else:
                failure = failure or value
        elif _paid_on_success(result):
            (affinity_gains if affinity else gains).append((scope, value))
    gains = gains or affinity_gains
    failure = failure or affinity_failure
    if not gains:
        return 0, failure, guild
    own = scopes.standing_scope.get(contract.get("minStanding") or "")
    primary = own if any(s == own for s, _ in gains) else gains[0][0]
    return sum(v for s, v in gains if s == primary), failure, guild


class ContractVariant(NamedTuple):
    """One mission variant from a contract generator (issue #240 follow-up).

    Was a bare positional tuple that grew to 12 fields (10 -> 11 for
    rank_name in 1.4.2, 11 -> 12 for rep_track in 2.2.0's reputation-track
    change, #161); every growth risked an off-by-one at one of the ``v[N]``
    reads and destructures it had then. Now scan_contract_generators builds
    it by keyword and _run_gen_missions reads it by field name, so a field
    that moves or a new one cannot put a value in the wrong field. A
    NamedTuple is still a plain tuple, and tests/test_mission_variant_tuple.py
    locks its fields and their order.
    """
    system_name: str
    success_xp: int
    failure_xp: int
    desc_key: str
    flags: list[str]
    spawns: dict
    difficulty: str | None
    has_bp: bool
    bp_chance: float
    bp_variant: str
    rank_name: str
    rep_track: str
    # The hostile and friendly groups with their ships (_extract_spawn_roster),
    # empty without the tag tree, and (personal, abandoned) cooldown minutes
    # (_extract_cooldown), None when the handler sets no availability.
    roster: tuple = ()
    cooldown: "tuple[int, int] | None" = None
    # The chance its ace pilot comes when its spawns list one (_spawn_chances:
    # AcePilotChance_BP and the like), 1 for certain.
    ace_chance: float = 1.0
    # The factions its hostile ships ask for (_hostile_factions), empty
    # without the tag tree; _variant_names names a Vanduul variant by it.
    hostile_factions: frozenset = frozenset()
    # What it gives with the faction's guild, beside success_xp, 0 for none.
    guild_xp: int = 0
    # A guild board mission (#822): its handler's missionBoardAvailability is
    # "Career", or it gives its guild reputation. Where one shares a title or
    # a description with an older mission, only the board's reputation
    # counts (_board_reputation_only).
    board: bool = False


def scan_contract_generators(
    contractgen_dir: Path,
    reputation_lookup: dict[str, int] | None = None,
    blueprint_pools: dict[str, list[str]] | None = None,
    entity_names: dict[str, str] | None = None,
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
    pool_names: dict[str, str] | None = None,
    standings_lookup: dict[str, str] | None = None,
    standing_track_lookup: dict[str, str] | None = None,
    template_lookup: dict[str, tuple[str, str]] | None = None,
    roots=None,
    template_properties: dict | None = None,
    reputation_scopes: "ReputationScopes | None" = None,
):
    """Scan contract generator XMLs for mission variants with different systems.

    *reputation_scopes* (:func:`read_reputation_scopes`) tells a contract's
    faction, guild and affinity reputation apart (:func:`_contract_reputation`);
    without it the guild and affinity scopes are the 5.0.0 ones.

    *template_lookup* (:func:`_build_template_lookup` of the sibling
    contracttemplates folder), *template_properties* (its ``properties``)
    and *roots* (the parsed contractgen XML roots,
    in file order) let _run_gen_missions hand over the parse it shares with
    the Battaglia RS-tag and calculated-reward scans (#522); each
    is worked out here when omitted, as it always was, so a call with the
    folder alone still works. A generation always hands both over: only
    the tests that call this directly (test_blueprint_pools.py,
    test_not_for_release.py) take the defaults.

    Returns tuple of:
        - missions: dict mapping title_key → [ContractVariant, ...]
        - mission_blueprints: dict title_key → dict system_name → dict pool_key →
          (pool_label, list of craftable item display names). pool_key is a
          single pool UUID, or a sorted tuple of UUIDs when one contract
          combines several pools under the same label (see the per-contract
          grouping below) — never plain pool_label: two distinct pools (e.g.
          two different contract variants' randomized reward sets for the
          same mission title) can easily share the same — usually empty,
          non-rank — label, and keying on the label alone silently merged
          their item lists into one undifferentiated block with no way to
          recover which items came from which pool (#360). pool_label still
          rides along per entry for the renderer's sub-heading, and preserves
          rank-tier sub-grouping derived from the pool filename (e.g.
          ``Rank 0–1`` / ``Rank 2–3`` / ``Rank 4`` from Shubin progression
          pools) — empty string
          for pools whose names don't encode a rank. Multiple system entries
          indicate per-region pools (e.g. Stanton vs Pyro Shubin HandMining);
          multiple pool entries within a system indicate either rank-tiered pools
          the same contract pulls from at different ranks, or genuinely distinct
          reward pools sharing the same title/system.
        - mission_items: dict mapping title_key → list of reward item display names
    Sorted by system name for consistent output.

    A contract that raises is skipped with a WARNING and leaves nothing behind.
    Raises ContractScanFailed when more contracts were skipped than gave a variant,
    or when the walk stopped on an error before any gave one. Each is meant to take
    a bug here, and game data should not be able to do it (see _spawn_count). Failing
    every category of the run is the deliberate trade: a set without most of its
    contracts must not be certified.
    """
    if not contractgen_dir.exists():
        return {}, {}, {}, {}

    reputation_lookup = reputation_lookup or {}
    blueprint_pools = blueprint_pools or {}
    entity_names = entity_names or {}
    pool_names = pool_names or {}
    standings_lookup = standings_lookup or {}
    standing_track_lookup = standing_track_lookup or {}
    reputation_scopes = reputation_scopes or ReputationScopes()
    missions: dict[str, list[ContractVariant]] = {}
    # Per-system, per-pool-identity (label, item list) entries. Keyed by pool
    # identity (a single pool UUID, or a sorted tuple of UUIDs one contract
    # combines under the same label) rather than pool_label alone, so
    # distinct pools stay distinct even when their label is the same empty
    # non-rank string (#360) — the renderer still groups by label for
    # display, e.g. ``[Stanton, Rank 0–1]`` / ``[Stanton, Rank 2–3]`` /
    # ``[Stanton, Rank 4]`` instead of one merged blob. Pools whose names
    # don't carry a rank token use an empty-string label and render with the
    # original system-only header, unless the renderer finds more than one
    # distinct item set under that header, in which case it falls back to a
    # per-pool sub-heading.
    mission_blueprints: dict[str, dict[str, dict]] = {}
    mission_bp_chance: dict[str, float] = {}
    mission_items: dict[str, list[str]] = {}
    walk_error = ""
    skipped_contracts = 0
    built_contracts = 0
    first_skip = ""

    # Build template lookup for contracts that inherit title/desc from templates
    if template_lookup is None:
        templates_dir = contractgen_dir.parent / "contracttemplates"
        if template_properties is None:
            template_properties = {}
        template_lookup = _build_template_lookup(
            templates_dir, xml_path_index=xml_path_index, records_dir=records_dir,
            properties=template_properties,
        )
    if template_properties is None:
        template_properties = {}

    if roots is None:
        roots = _parse_xml_roots(
            _indexed_xml_files(contractgen_dir, xml_path_index, records_dir)
        )
    try:
        for root in roots:
            # Career handlers contain CareerContract children, and their
            # one-time intro missions as plain Contract children of
            # introContracts; List and LinearSeries handlers contain Contract
            # children (#822: the intros and the LinearSeries chain, Eckhart's
            # crime family bounties, were never read).
            handler_configs = [
                (".//ContractGeneratorHandler_Career",
                 ".//CareerContract | ./introContracts/Contract"),
                (".//ContractGeneratorHandler_List", ".//Contract"),
                (".//ContractGeneratorHandler_LinearSeries", ".//Contract"),
            ]

            known_systems = _SYSTEM_TOKENS
            # Intra-system region markers used by Headhunters / CFP / etc.
            # to partition contracts within a single system (different pools
            # per region). Matches ``RegionA``, ``RegionB1``, etc.
            _region_token_re = re.compile(r"^Region[A-Z][0-9]*$")

            def _extract_system(name: str, fallback: str) -> str:
                """Pick system token(s) from *name*, else *fallback*.

                Splits on both ``_`` and ``/`` to handle dual-system contract
                debugNames like ``Shubin_RG_Discovery_ShipMining_Nyx/Stanton_Stileron``
                (tokens = ..., ``Nyx/Stanton``, ...). When an intra-system
                ``Region<X>`` token follows the system, append it so pools
                that differ within a single system (e.g. Pyro RegionA vs
                RegionC Headhunters contracts) get separate labels.
                """
                if not name:
                    return fallback
                sys_token = None
                region_token = None
                for token in name.split("_"):
                    sub = token.split("/")
                    if sub and all(s in known_systems for s in sub):
                        sys_token = token
                        region_token = None  # reset — a later system wins
                    elif sys_token and _region_token_re.match(token):
                        region_token = token
                if sys_token is None:
                    return fallback
                return f"{sys_token} {region_token}" if region_token else sys_token

            for handler_xpath, contract_xpath in handler_configs:
                for handler in root.findall(handler_xpath):
                    if handler.get("notForRelease") == "1":
                        continue
                    debug_name = handler.get("debugName", "")

                    handler_system_name = _extract_system(debug_name, debug_name or "Unknown")

                    # Extract handler-level flags from defaultAvailability
                    handler_flags = []
                    da = handler.find(".//defaultAvailability")
                    if da is not None:
                        if da.get("onceOnly") == "1":
                            handler_flags.append("Unique")
                    # Chain detection: has prerequisite completed contract tags
                    has_chain_prereqs = len(handler.findall(".//ContractPrerequisite_CompletedContractTags")) > 0
                    if has_chain_prereqs:
                        handler_flags.append("Chain")

                    # Extract handler-level spawn breakdown: the spawn groups
                    # at handler scope that sit in no mission property, which
                    # a contract with no spawn group of its own inherits (the
                    # handler's properties reach every contract through
                    # _merged_properties). Exclude spawns nested inside the
                    # handler's CareerContract children AND its
                    # introContracts' Contract wrapper so the fallback
                    # inherits only genuine handler-scope defaults, not a
                    # union of every sibling contract's roster (#186) —
                    # including the one-time intro mission's own roster, which
                    # uses the plain <Contract> tag, not <CareerContract>.
                    handler_scope = ("CareerContract", "Contract", "MissionProperty")
                    handler_roster: tuple = ()
                    handler_factions: frozenset = frozenset()
                    try:
                        handler_spawns = _extract_spawn_counts(
                            handler, exclude_within=handler_scope
                        )
                        if _SHIP_SPAWNS:
                            handler_roster = _extract_spawn_roster(
                                handler, _SHIP_SPAWNS, exclude_within=handler_scope,
                            )
                            handler_factions = _hostile_factions(
                                handler, _SHIP_SPAWNS, exclude_within=handler_scope)
                    except Exception as e:
                        # Outside the per-contract try, so a failure here used to end
                        # the whole scan. The contracts' own spawns still count.
                        logger.warning(
                            f"Skipped the shared spawns of handler {debug_name or '?'}: "
                            f"{type(e).__name__}: {e}"
                        )
                        handler_spawns = _empty_spawn_breakdown()
                        handler_roster = ()
                        handler_factions = frozenset()
                    handler_availability = handler.find("defaultAvailability")
                    on_board = (
                        handler_availability is not None
                        and handler_availability.get("missionBoardAvailability") == "Career"
                    )
                    # The handler's own Title and Description, which a
                    # contract with none of its own shows (#822: the Verified
                    # Bounties and Adagio's lawful salvage have theirs only here).
                    handler_params = handler.find("./contractParams")
                    handler_strings = {}
                    if handler_params is not None:
                        for param in ("Title", "Description"):
                            found = handler_params.find(f".//ContractStringParam[@param='{param}']")
                            if found is not None:
                                handler_strings[param] = found.get("value", "").lstrip("@")

                    contracts = handler.xpath(contract_xpath)

                    for contract in contracts:
                        try:
                            if contract.get("notForRelease") == "1":
                                continue

                            # Prefer the contract's own debugName when picking
                            # a system token — one handler can host contracts
                            # for multiple systems (Shubin Rank0 has Stanton &
                            # Pyro Intro siblings) and the handler name carries
                            # rank info, not region.
                            contract_name = contract.get("debugName", "")
                            system_name = _extract_system(contract_name, handler_system_name)
                            # Extract title and description keys
                            title_param = contract.find(".//ContractStringParam[@param='Title']")
                            desc_param = contract.find(".//ContractStringParam[@param='Description']")

                            title_key = ""
                            desc_key = ""

                            if title_param is not None:
                                title_key = title_param.get("value", "").lstrip("@")
                            if desc_param is not None:
                                desc_key = desc_param.get("value", "").lstrip("@")

                            # Resolve either key from the contract template when
                            # the inline ContractStringParam is missing. The
                            # previous version only triggered this fallback when
                            # *title* was missing — so a contract with a title
                            # but no desc_param silently dropped its description
                            # path, and its title_key never appeared in
                            # unique_desc_keys. That meant no BP / stats block
                            # ever got written for that mission's desc (e.g.
                            # Jorrit Dossier P2M4 "Updated Power Usage Data" in
                            # 4.7.177's output).
                            if not title_key:
                                title_key = handler_strings.get("Title", "")
                            if not desc_key:
                                desc_key = handler_strings.get("Description", "")
                            if not title_key or not desc_key:
                                tmpl_uuid = contract.get("template", "")
                                if tmpl_uuid and tmpl_uuid in template_lookup:
                                    tmpl_title, tmpl_desc = template_lookup[tmpl_uuid]
                                    if not title_key:
                                        title_key = tmpl_title
                                    if not desc_key:
                                        desc_key = tmpl_desc

                            # Reject CIG's system-sentinel loc-keys — a few
                            # contracts (e.g. citizensforprosperity_destroyitems,
                            # thecollector) have ``Title`` or ``Description``
                            # set to ``@LOC_UNINITIALIZED`` / ``@LOC_EMPTY`` /
                            # ``@LOC_PLACEHOLDER``. These resolve at runtime
                            # to literal strings like ``<= UNINITIALIZED =>``
                            # that the game renders anywhere a reference fails
                            # to bind. If we let them enter ``missions`` /
                            # ``mission_blueprints``, the augmentation
                            # machinery writes the full POTENTIAL BLUEPRINTS
                            # / ITEM REWARDS / MISSION DETAILS block into
                            # the sentinel itself, corrupting *every* UI
                            # surface in-game that falls back to that
                            # sentinel (most visibly, the Primary Objectives
                            # panel for hauling contracts whose item entity
                            # class has no loc-name).
                            if title_key in _SENTINEL_LOC_KEYS:
                                title_key = ""
                            if desc_key in _SENTINEL_LOC_KEYS:
                                desc_key = ""

                            if not title_key:
                                continue

                            # Extract blueprint pool UUID and drop chance if present.
                            # Record the pool under the variant's system_name
                            # so the main loop can emit per-region sub-sections
                            # when a title_key spans multiple systems with
                            # distinct pools (e.g. Shubin FPSMine Stanton vs
                            # Pyro Intro both use
                            # Shubin_Industrial_HandMining_Intro_Local_Desc_001
                            # but award different pools).
                            #
                            # A single contract can carry MULTIPLE
                            # ``BlueprintRewards`` elements pointing at
                            # distinct pools — e.g. the 4.8-era Adagio
                            # mining missions reward FPS gear via one pool
                            # AND ship components via another in the same
                            # contract. Earlier code used ``if system_name
                            # not in per_system: per_system[...] = pool_items``,
                            # which kept only the first pool and silently
                            # dropped the rest. Merge with order-preserving
                            # de-dup so every pool's items surface, while
                            # still suppressing duplicates when the same
                            # title_key is hit again later in the loop with
                            # the identical pool set.
                            contract_has_bp = False
                            contract_bp_chance = 0.0
                            first_bp_chance = None
                            contract_bp_variant = contract.get("debugName", "")
                            # Accumulate this contract's own BlueprintRewards
                            # locally, grouped by pool_label, before merging
                            # into mission_blueprints (#360). This preserves
                            # two existing behaviors: pools sharing a label
                            # within ONE contract still combine into one list
                            # (Adagio: an FPS-gear pool and a ship-component
                            # pool always awarded together by the same
                            # contract), while pools with different labels
                            # stay separate (Shubin rank tiers). The key
                            # passed to _merge_blueprint_pool is THIS
                            # contract's own set of pool UUIDs for that
                            # label, so a DIFFERENT contract variant that
                            # happens to share (title, system, label) with
                            # this one -- e.g. two alternate reward pools of
                            # the same-titled mission -- lands under its own
                            # key instead of being silently flattened into
                            # this contract's list. Re-encountering the
                            # identical pool set (same contract re-parsed, or
                            # a genuinely repeated variant) still produces
                            # the same key and dedupes as before.
                            contract_pools_by_label: dict[str, tuple[list[str], list[str]]] = {}
                            for bp_elem in contract.iter("BlueprintRewards"):
                                pool_uuid = bp_elem.get("blueprintPool", "")
                                null_uuid = "00000000-0000-0000-0000-000000000000"
                                if pool_uuid and pool_uuid != null_uuid and pool_uuid in blueprint_pools:
                                    contract_has_bp = True
                                    pool_items = blueprint_pools[pool_uuid]
                                    # Derive the rank-tier label from the pool's
                                    # filename. Pools without a rank token (most
                                    # one-off pools, plus region-based pools whose
                                    # geographic label is already covered by the
                                    # system_name dimension) produce empty string,
                                    # which keeps their sub-section header at the
                                    # bare ``[system_name]`` shape.
                                    pool_label = _pool_rank_label(pool_names.get(pool_uuid, ""))
                                    label_uuids, label_items = contract_pools_by_label.setdefault(pool_label, ([], []))
                                    label_uuids.append(pool_uuid)
                                    for item in pool_items:
                                        if item not in label_items:
                                            label_items.append(item)
                                    try:
                                        contract_bp_chance = float(bp_elem.get("chance", "1"))
                                    except (ValueError, TypeError):
                                        contract_bp_chance = 1.0
                                    if first_bp_chance is None:
                                        first_bp_chance = contract_bp_chance

                            # Extract item rewards
                            null_uuid = "00000000-0000-0000-0000-000000000000"
                            item_names = []
                            if entity_names:
                                for item_elem in contract.findall(".//ContractResult_Item"):
                                    ec = item_elem.get("entityClass", "")
                                    if ec and ec != null_uuid and ec in entity_names:
                                        name = entity_names[ec]
                                        if name not in item_names:
                                            item_names.append(name)
                                for weighted_elem in contract.findall(".//ItemAwardEntityClass"):
                                    ec = weighted_elem.get("entityClass", "")
                                    if ec and ec != null_uuid and ec in entity_names:
                                        name = entity_names[ec]
                                        if name not in item_names:
                                            item_names.append(name)

                            # Reputation from the ContractResult_LegacyReputation
                            # blocks: the faction's on success, its first loss,
                            # and the guild's (_contract_reputation, #822).
                            success_xp, failure_xp, guild_xp = _contract_reputation(
                                contract, reputation_lookup, reputation_scopes)

                            # Fallback: some contracts (e.g. CleanAir bulk hauls)
                            # use ContractResult_ScenarioProgress with a flat
                            # PointsToAward attribute instead of LegacyReputation.
                            # First missionResults Bool="1" marks it as the
                            # success-outcome reward.
                            if success_xp == 0:
                                for sp in contract.findall(".//ContractResult_ScenarioProgress"):
                                    points = sp.get("PointsToAward", "")
                                    if not points:
                                        continue
                                    first_result = sp.find("./missionResults/Bool")
                                    if first_result is None or first_result.get("value") != "1":
                                        continue
                                    try:
                                        val = int(float(points))
                                    except (ValueError, TypeError, OverflowError):
                                        continue
                                    if val > 0:
                                        success_xp = val
                                        break

                            # Extract per-contract flags (starter = no minStanding requirement)
                            contract_flags = list(handler_flags)  # inherit handler flags
                            min_standing = contract.get("minStanding", "")
                            null_uuid = "00000000-0000-0000-0000-000000000000"
                            # A contract with no standing requirement at handler intro level is a starter
                            # (detected by debugName containing "Intro" or being first in a career chain)
                            contract_debug = contract.get("debugName", "")
                            if "Intro" in contract_debug or "intro" in contract_debug:
                                if "Starter" not in contract_flags:
                                    contract_flags.append("Starter")

                            # The spawns the contract runs with: its template's,
                            # handler's and own mission properties merged by
                            # name, a group whose chance is 0 left out, and the
                            # handler's spawns that sit in no property when the
                            # contract has no spawn group of its own.
                            props = _merged_properties(
                                template_properties.get(contract.get("template", "")),
                                handler, contract,
                            )
                            chances = _spawn_chances(props)
                            scopes, own_spawns = _contract_spawn_scopes(props, contract)
                            label_chances: dict[str, float] = {}
                            spawns = _extract_spawn_counts(
                                scopes, chances=chances, label_chances=label_chances)
                            roster = ()
                            factions: frozenset = frozenset()
                            if _SHIP_SPAWNS:
                                roster = _extract_spawn_roster(
                                    scopes, _SHIP_SPAWNS, chances=chances)
                                factions = _hostile_factions(
                                    scopes, _SHIP_SPAWNS, chances=chances)
                            if not own_spawns:
                                for bucket, items in handler_spawns.items():
                                    for label, count in items.items():
                                        _add_spawn(spawns, bucket, label, count)
                                roster += handler_roster
                                factions |= handler_factions
                            cooldown = _extract_cooldown(handler_availability, contract)

                            # Extract per-contract difficulty
                            contract_difficulty = _extract_difficulty(contract)

                            # Resolve minStanding UUID to a reputation rank name
                            # and its reputation TRACK (e.g. "Security" vs the
                            # generic "Standing"/Contractor track — some
                            # factions have both; see issue #161).
                            rank_name = standings_lookup.get(min_standing, "") if min_standing else ""
                            rep_track = standing_track_lookup.get(min_standing, "") if min_standing else ""

                            # Add all missions (not just those with XP/blueprint data)
                            variant = ContractVariant(
                                system_name=system_name,
                                success_xp=success_xp,
                                failure_xp=failure_xp,
                                guild_xp=guild_xp,
                                board=on_board or guild_xp > 0,
                                desc_key=desc_key,
                                flags=contract_flags,
                                spawns=spawns,
                                roster=roster,
                                cooldown=cooldown,
                                ace_chance=label_chances.get("Ace Pilots", 1.0),
                                hostile_factions=factions,
                                difficulty=contract_difficulty,
                                has_bp=contract_has_bp,
                                bp_chance=contract_bp_chance,
                                bp_variant=contract_bp_variant,
                                rank_name=rank_name,
                                rep_track=rep_track,
                            )
                            # After the call: a title with no variants would read
                            # as every variant having a blueprint (all([]) is True).
                            if title_key not in missions:
                                missions[title_key] = []
                            missions[title_key].append(variant)
                            built_contracts += 1

                            # Only now, so a contract that raised above leaves no
                            # blueprints or items under its title.
                            for pool_label, (label_uuids, label_items) in (
                                contract_pools_by_label.items()
                            ):
                                _merge_blueprint_pool(
                                    mission_blueprints, title_key, system_name,
                                    tuple(sorted(label_uuids)), label_items, pool_label,
                                )
                            if first_bp_chance is not None and title_key not in mission_bp_chance:
                                mission_bp_chance[title_key] = first_bp_chance
                            if item_names and title_key not in mission_items:
                                mission_items[title_key] = item_names

                            # Sub-contracts override title/desc but inherit
                            # everything else from the parent contract.
                            for sub in contract.findall(".//subContracts/SubContract"):
                                sub_title_p = sub.find(".//ContractStringParam[@param='Title']")
                                sub_desc_p = sub.find(".//ContractStringParam[@param='Description']")
                                sub_title = sub_title_p.get("value", "").lstrip("@") if sub_title_p is not None else ""
                                sub_desc = sub_desc_p.get("value", "").lstrip("@") if sub_desc_p is not None else ""
                                if not sub_title or sub_title in _SENTINEL_LOC_KEYS:
                                    continue
                                if sub_desc in _SENTINEL_LOC_KEYS:
                                    sub_desc = ""
                                if sub_title not in missions:
                                    missions[sub_title] = []
                                missions[sub_title].append(
                                    variant._replace(desc_key=sub_desc or desc_key)
                                )
                                if contract_has_bp and sub_title != title_key:
                                    # Reuse contract_pools_by_label (already
                                    # scanned above) instead of re-iterating
                                    # contract.iter("BlueprintRewards") -- a
                                    # sub-contract inherits the SAME parent
                                    # contract's pools, so this is the same
                                    # data, not a fresh scan.
                                    for pool_label, (label_uuids, label_items) in contract_pools_by_label.items():
                                        _merge_blueprint_pool(
                                            mission_blueprints, sub_title, system_name,
                                            tuple(sorted(label_uuids)), label_items, pool_label,
                                        )
                                    if sub_title not in mission_bp_chance:
                                        mission_bp_chance[sub_title] = contract_bp_chance

                        except Exception as e:
                            # WARNING, as the ship and component generators log a bad
                            # file. A normal run does not show DEBUG, and a bug in this
                            # block loses every contract's variants, not just one's.
                            skip = f"{contract.get('debugName', '?')}: {type(e).__name__}: {e}"
                            logger.warning(f"Skipped contract {skip}")
                            skipped_contracts += 1
                            first_skip = first_skip or skip

        # Sort variants by system name for consistent output (Stanton first, then others alphabetically)
        for title_key in missions:
            missions[title_key].sort(key=lambda v: (v.system_name != "Stanton", v.system_name))

    except Exception as e:
        logger.warning(f"Error scanning contract generators: {e}")
        walk_error = f"{type(e).__name__}: {e}"

    # Outside the try above, which would only log it. main() has written no INI yet,
    # so the old set stays whole and the worker leaves its stamp empty.
    if skipped_contracts > built_contracts:
        raise ContractScanFailed(
            skipped_contracts, skipped_contracts + built_contracts, first_skip
        )
    if walk_error and not built_contracts:
        raise ContractScanFailed(0, 0, walk_error)

    logger.info(f"Contract generators: {len(missions)} missions, {len(mission_blueprints)} with blueprints, {len(mission_items)} with items")
    return missions, mission_blueprints, mission_bp_chance, mission_items


def _calculated_reward_titles_in(root: ET.Element, titles: set[str]) -> None:
    """Add the title keys of one contractgen file's contracts that use
    ContractResult_CalculatedReward to *titles* (#413 investigation). That
    reward type is computed dynamically in-game rather than stored as a
    fixed number anywhere in the mission data, so a title using it can
    never get a static rep tag no matter how the extractor improves --
    distinct from a title that simply awards no reputation at all
    (blueprint-only or item-only rewards), which is a separate, equally
    correct "nothing to show" case.

    A separate scan rather than a 13th ContractVariant field for a value
    only the end-of-run diagnostic needs. _run_gen_missions runs it on each
    root of the contractgen parse scan_contract_generators already makes,
    rather than walking the files again once a zero-XP title turns up
    (#522).
    """
    for contract in root.findall(".//CareerContract") + root.findall(".//Contract"):
        if contract.find(".//ContractResult_CalculatedReward") is None:
            continue
        title_param = contract.find(".//ContractStringParam[@param='Title']")
        if title_param is not None:
            titles.add(title_param.get("value", "").lstrip("@"))


def _blueprint_material_uids(root: ET.Element) -> list[str]:
    """Every material UUID a blueprint names, in document order, via both
    ``CraftingCost_Resource resource=...`` and ``CraftingCost_Item
    entityClass=...`` ("" where the attribute is missing).

    The two element types serve different blueprint slots:

    * ``CraftingCost_Resource`` points at an abstract resource-type UUID
      (e.g. the "agricium" resource pool); it appears INSIDE every
      carryable variant of that commodity as a tag reference, which is
      how the downstream resolver in :func:`_build_uuid_to_commodity`
      maps the UUID back to the commodity name. The FRAME slot in most
      laser-cannon blueprints uses this path.

    * ``CraftingCost_Item`` points directly at a carryable's own
      ``__ref`` UUID (the entity-class UUID). The EMITTER and APERTURE
      IRIS slots on the Omnisky III, for example, reference
      ``harvestable_mineral_1h_hadanite.xml`` and ``..._dolivine.xml``
      by their entity UUIDs. Pre-1.4.1 the scanner only picked up the
      Resource path, so every gem component (Hadanite/Aphorite/
      Dolivine/Janalite) was silently absent from the ``[CF]`` tag and
      Mining Compendium augmentation.

    Both UUID types share the same downstream resolution mechanism
    (substring search inside carryable XML content), so
    scan_crafting_blueprints' single blueprint pass collects them into one
    set, leaving out "" and the zero UUID.
    """
    uids: list[str] = []
    for elem in root.iter():
        ptype = _poly_type(elem)
        if ptype == "CraftingCost_Resource":
            uids.append(elem.get("resource", ""))
        elif ptype == "CraftingCost_Item":
            uids.append(elem.get("entityClass", ""))
    return uids


# A slot's quality ramp, by the element type that states it: "_Linear"
# scales the stat, "_LinearIntegerAdditive" adds whole units (power plant
# pips). Any other kind is left out rather than drawn wrong.
_CRAFT_RAMP_KINDS = {
    "CraftingGameplayPropertyModifierValueRange_Linear": False,
    "CraftingGameplayPropertyModifierValueRange_LinearIntegerAdditive": True,
}
_ZERO_UUID = "00000000-0000-0000-0000-000000000000"


def _float_attr(elem: ET.Element, *names: str) -> float | None:
    for name in names:
        raw = elem.get(name)
        if raw not in (None, ""):
            try:
                return float(raw)
            except ValueError:
                return None
    return None


def _craft_cost_amount(cost: ET.Element) -> tuple[float, str]:
    """A cost option's amount and unit: SCU for a ``CraftingCost_Resource``
    (``quantity/SStandardCargoUnit@standardCargoUnits``, or a centi- or
    micro-SCU unit should CIG use one), a count of pieces for a
    ``CraftingCost_Item`` (a bare ``quantity``)."""
    if _poly_type(cost) == "CraftingCost_Item":
        return _float_attr(cost, "quantity") or 0.0, "unit"
    quantity = cost.find("quantity")
    for unit in (quantity if quantity is not None else []):
        kind = _poly_type(unit)
        if kind == "SStandardCargoUnit":
            return _float_attr(unit, "standardCargoUnits") or 0.0, "scu"
        if kind == "SCentiCargoUnit":
            return (_float_attr(unit, "centiSCU") or 0.0) / 100, "scu"
        if kind == "SMicroCargoUnit":
            return (_float_attr(unit, "microSCU") or 0.0) / 1_000_000, "scu"
    return _float_attr(cost, "quantity") or 0.0, "scu"


def _craft_slot_modifiers(select: ET.Element) -> list[dict]:
    """The stats one slot's quality moves: each as ``{"stat": record uuid,
    "add": bool, "s": [[q_start, q_end, at_start, at_end], ...]}``.

    Read from the slot's own ``context`` only, so a group never takes its
    inner slots' ramps. A ramp can come in segments (0.95 to 1.0 over
    0-499, then 1.0 to 1.05 over 500-1000), kept one row each."""
    context = select.find("context")
    if context is None:
        return []
    mods = []
    for elem in context.iter():
        if _poly_type(elem) != "CraftingGameplayPropertyModifierCommon":
            continue
        stat = elem.get("gameplayPropertyRecord", "")
        ranges = elem.find("valueRanges")
        if not stat or stat == _ZERO_UUID or ranges is None:
            continue
        for additive in (False, True):
            segments = []
            for rng in ranges:
                if _CRAFT_RAMP_KINDS.get(_poly_type(rng)) is not additive:
                    continue
                prefix = "additiveModifier" if additive else "modifier"
                start = _float_attr(rng, f"{prefix}AtStart", "modifierAtStart")
                end = _float_attr(rng, f"{prefix}AtEnd", "modifierAtEnd")
                if start is None or end is None:
                    continue
                segments.append([int(_float_attr(rng, "startQuality") or 0),
                                 int(_float_attr(rng, "endQuality") or 1000),
                                 round(start, 4), round(end, 4)])
            if segments:
                mods.append({"stat": stat, "add": additive, "s": segments})
    return mods


def _craft_name_info(select: ET.Element) -> tuple[str, str]:
    """A select's ``nameInfo``: (displayName loc ref, debugName)."""
    info = select.find("nameInfo")
    if info is None:
        return "", ""
    return info.get("displayName", ""), info.get("debugName", "")


def _blueprint_order_facts(root: ET.Element) -> dict | None:
    """A blueprint's crafting slots for the SCO Order tab, or None.

    Reads the first tier's ``mandatoryCost``: a ``CraftingCost_Select``
    whose options are slots (a select holding materials) or groups (a select
    holding selects). A group that needs fewer of its options than it has
    ("any 2 of these 3") is a pick: its slots carry the pick's index in
    ``"g"``. Each slot is ``{"name": loc ref, "debug": debugName, "mat":
    material uuid, "u": "scu"|"unit", "q": amount, "min": lowest quality,
    "mods": [...]}``. Every slot has one material today; a slot with several
    ("choose one material") keeps the first.
    """
    tier = next((e for e in root.iter() if _poly_type(e) == "CraftingBlueprintTier"), None)
    mandatory = (tier if tier is not None else root).find(".//mandatoryCost")
    if mandatory is None:
        return None
    top = next((c for c in mandatory if _poly_type(c) == "CraftingCost_Select"), None)
    if top is None:
        return None
    slots: list[dict] = []
    picks: list[dict] = []

    def walk(select: ET.Element, group: int | None) -> None:
        options = select.find("options")
        children = list(options) if options is not None else []
        inner = [c for c in children if _poly_type(c) == "CraftingCost_Select"]
        costs = [c for c in children
                 if _poly_type(c) in ("CraftingCost_Resource", "CraftingCost_Item")]
        if inner:
            need = int(_float_attr(select, "count") or len(inner))
            if 0 < need < len(inner):
                picks.append({"n": len(inner), "k": need})
                inner_group = len(picks) - 1
            else:
                inner_group = group
            for child in inner:
                walk(child, inner_group)
        if not costs:
            return
        cost = costs[0]
        ref = cost.get("resource") if _poly_type(cost) == "CraftingCost_Resource" \
            else cost.get("entityClass")
        if not ref or ref == _ZERO_UUID:
            return
        amount, unit = _craft_cost_amount(cost)
        name, debug = _craft_name_info(select)
        slot = {"name": name, "debug": debug, "mat": ref, "u": unit,
                "q": round(amount, 6), "min": int(_float_attr(cost, "minQuality") or 0),
                "mods": _craft_slot_modifiers(select)}
        if group is not None:
            slot["g"] = group
        slots.append(slot)

    walk(top, None)
    if not slots:
        return None
    return {"slots": slots, "picks": picks}


def _crafted_property_names(props_dir: Path, loc_index: dict[str, str],
                            xml_path_index: dict | None = None,
                            records_dir: Path | None = None) -> dict[str, tuple[str, str]]:
    """Crafted stat record uuid -> (stat key, display name), from
    ``crafting/craftedproperties``. The name comes from the record's
    ``propertyName`` loc ref, else its file name."""
    out: dict[str, tuple[str, str]] = {}
    if not props_dir.exists():
        return out
    files = (_index_rglob(xml_path_index, props_dir, records_dir)
             if xml_path_index is not None and records_dir is not None
             else props_dir.rglob("*.xml"))
    for xml_file in sorted(files):
        try:
            root = _parse_xml_file(xml_file)
        except ET.ParseError:
            continue
        ref = root.get("__ref", "")
        if not ref:
            continue
        key = xml_file.stem.lower()
        name = _craft_loc(loc_index, root.get("propertyName", "")) or _humanize_debug_name(key)
        out[ref] = (key, name)
    return out


def _craft_loc_index(loc: dict[str, str]) -> dict[str, str]:
    """``loc`` keyed as the slot and stat refs are matched: ``,P`` suffix
    stripped and lower case (an exact lookup misses CIG's slot names)."""
    return {k.split(",")[0].lower(): v for k, v in loc.items()}


def _craft_loc(loc_index: dict[str, str], ref: str) -> str:
    """A ``@loc_key`` ref's text from :func:`_craft_loc_index`; "" when none."""
    if not ref or not ref.startswith("@"):
        return ""
    return (loc_index.get(ref[1:].lower()) or "").strip()


def _humanize_debug_name(name: str) -> str:
    """``ARMOURED CARAPACE`` or ``wiring:`` or ``gpp_item_health`` as a label."""
    words = re.sub(r"[^A-Za-z0-9]+", " ", name).split()
    if words and words[0].lower() == "gpp":
        words = words[1:]
    return " ".join(words).capitalize()


def _poly_type(elem: ET.Element) -> str:
    """Return the effective polymorphic type of a DataForge element.

    Historically CIG/unforge emitted elements like
    ``<CraftingProcess_Base __polymorphicType="CraftingProcess_Creation" ... />``
    and the generator filtered on the attribute. Newer unforge builds drop
    ``__type``/``__polymorphicType`` entirely and emit the concrete type as
    the element tag itself
    (``<CraftingProcess_Creation ... />``), which silently zeros out every
    attribute-based filter. Returning ``__polymorphicType or elem.tag`` makes
    every call site compatible with both formats without branching.
    """
    return elem.get("__polymorphicType") or elem.tag


def _normalize_commodity_name(raw: str) -> str:
    """Strip ore_/raw-style prefixes and suffixes to get the canonical commodity stem.

    CIG has multiple carryable variants per commodity — refined (``commodity_metal_iron``),
    raw ore (``commodity_metal_ore_iron`` or ``commodity_mineral_hephaestanite_raw``),
    processed, etc. — and the regex used to extract the stem sometimes captures the
    variant prefix/suffix. Normalize everything back to the commodity root so the
    downstream loc-key lookup finds a match.
    """
    n = raw.lower()
    for prefix in ("ore_", "raw_", "processed_", "refined_"):
        if n.startswith(prefix):
            n = n[len(prefix):]
    for suffix in ("_ore", "_raw", "_processed", "_refined"):
        if n.endswith(suffix):
            n = n[: -len(suffix)]
    return n


def _build_uuid_to_commodity(
    uuids: set[str],
    carryables_dir: Path,
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
) -> dict[str, str]:
    """Map resource UUIDs to commodity internal names by scanning carryable entity files."""
    uuid_names: dict[str, str] = {}
    if not carryables_dir.exists() or not uuids:
        return uuid_names
    _files = (
        _index_rglob(xml_path_index, carryables_dir, records_dir)
        if xml_path_index is not None and records_dir is not None
        else carryables_dir.rglob("*.xml")
    )
    commodity_by_file: dict[Path, str] = {}
    for xml_file in _files:
        # Two filename schemas cover all carryable variants:
        #   - bulk:       carryable_*_commodity_(metal|mineral|...)_<name>(_a..d)?
        #   - handheld:   harvestable_(mineral|metal|ore)_(1h|2h)_<name>
        # The handheld schema is where hand-mineable gems live
        # (Hadanite/Aphorite/Dolivine/Janalite); pre-1.4.1 only the
        # bulk schema was recognised, so blueprints referencing a gem
        # via ``CraftingCost_Item entityClass=<harvestable_uuid>`` had
        # no commodity name to map to and silently fell out.
        m = re.search(
            r"(?:commodity_(?:metal|mineral|minerals|nonmetal|gas)|"
            r"harvestable_(?:mineral|metal|ore)_\dh)_(\w+?)(?:_[a-d])?$",
            xml_file.stem,
        )
        if m:
            commodity_by_file[xml_file] = m.group(1)
    # A carryable whose filename names no commodity can add nothing, so only
    # the others are read (#522: 658 of the 2,570 carryables on a LIVE cache).
    for xml_file in open_ahead(list(commodity_by_file)):
        try:
            content = xml_file.read_text(encoding="utf-8", errors="ignore")
            matched_uuids = [u for u in uuids if u in content]
            if not matched_uuids:
                continue
            commodity = _normalize_commodity_name(commodity_by_file[xml_file])
            for uid in matched_uuids:
                uuid_names[uid] = commodity
        except Exception:
            pass
    return uuid_names


_COMMODITY_LOC_PREFIX = "items_commodities_"


def _commodity_loc_keys(loc: dict[str, str]) -> list[tuple[str, str]]:
    """``(key, key.lower())`` for every ``items_commodities_*`` key in *loc*
    (case-insensitive), in loc order: what every
    :func:`_discover_commodity_loc_pairs` call scans, worked out once
    instead of lowercasing all ~91k loc keys for each commodity (#522)."""
    keys = []
    for key in loc:
        klow = key.lower()
        if klow.startswith(_COMMODITY_LOC_PREFIX):
            keys.append((key, klow))
    return keys


def _discover_commodity_loc_pairs(
    internal_name: str,
    loc: dict[str, str],
    commodity_keys: list[tuple[str, str]] | None = None,
) -> list[tuple[str, str]]:
    """Find every (name_key, desc_key) pair in *loc* for a given commodity stem.

    Scans loc case-insensitively for ``items_commodities_<name>*`` keys and pairs
    each name-style key (refined, _ore, _raw, etc.) with its matching desc key.
    CIG's loc typos mean descs may end in either ``_desc`` or ``_des`` — both are
    accepted. Returning every matching variant means a refined and a raw form
    both get the [CF] tag + BLUEPRINT DATA block.

    *commodity_keys* is :func:`_commodity_loc_keys` of *loc*, for a caller
    that asks about many commodities; it is worked out here when omitted.
    """
    prefix = f"{_COMMODITY_LOC_PREFIX}{internal_name.lower()}"
    name_keys: list[str] = []
    desc_by_base: dict[str, str] = {}  # lowercase name stem -> actual desc key

    if commodity_keys is None:
        commodity_keys = _commodity_loc_keys(loc)
    for key, klow in commodity_keys:
        if not klow.startswith(prefix):
            continue
        if klow.endswith("_desc"):
            desc_by_base[klow[:-5]] = key
        elif klow.endswith("_des"):
            desc_by_base.setdefault(klow[:-4], key)
        else:
            name_keys.append(key)

    pairs: list[tuple[str, str]] = []
    for name_key in name_keys:
        desc_key = desc_by_base.get(name_key.lower())
        if desc_key:
            pairs.append((name_key, desc_key))
    return pairs


# Friendly labels for the raw DataForge blueprint category paths (the fallback
# grouped-component lines). Keyed on the trailing path segment, so
# ``vehiclegear/powerplant`` → "Power Plants" and a blueprint right in
# ``vehiclegear`` (the ore pods, some mining modules) → "Vehicle Gear".
# Unknown segments fall back to a title-cased version of the last segment.
_CRAFT_CATEGORY_LABELS: dict[str, str] = {
    "powerplant": "Power Plants",
    "cooler": "Coolers",
    "radar": "Radars",
    "shield": "Shields",
    "quantumdrive": "Quantum Drives",
    "jumpdrive": "Jump Drives",
    "nozzle": "Refuel Nozzles",
    "refuelling": "Refuel Nozzles",
    "scanner": "Scanners",
    "qed": "Quantum Enforcement Devices",
    "vehiclegear": "Vehicle Gear",
}


def _humanize_craft_category(cat: str) -> str:
    """Turn a raw blueprint category path into a player-facing label.

    ``vehiclegear/powerplant`` → "Power Plants"; ``vehiclegear/refuelling/nozzle``
    → "Refuel Nozzles". Unknown categories title-case their last segment so the
    output is always readable rather than a raw slash path.
    """
    parts = [p for p in cat.split("/") if p]
    if not parts:
        return cat
    label = _CRAFT_CATEGORY_LABELS.get(parts[-1].lower())
    if label:
        return _t(label)
    if len(parts) >= 2:
        label = _CRAFT_CATEGORY_LABELS.get("/".join(parts[-2:]).lower())
        if label:
            return label
    return parts[-1].replace("_", " ").title()


def _craft_usage_key(category_path: str):
    """Classify a raw blueprint category path into a craft-usage category name
    (a key of tag_builder.DEFAULT_COMMODITY_USAGE_MAPPING), or None to skip.

    This is the tag-side classifier. It is finer-grained than the journal's
    ``_humanize_craft_category`` on purpose (ship weapons split by damage type),
    but both read the same ``crafting/…`` path vocabulary — keep them in sync
    when CIG adds a category. Returns the exact mapping-key name so render_tag
    styles it (a mismatch would surface the raw name unstyled).
    """
    p = (category_path or "").lower()
    if "$templates" in p:
        return None
    if "quantumdrive" in p:
        return "Quantum Drive"
    if "powerplant" in p:
        return "Power Plant"
    if "cooler" in p:
        return "Cooler"
    if "/shield" in p:
        return "Shield"
    if "/radar" in p:
        return "Radar"
    if "mininglaser" in p:
        return "Mining Laser"
    if "tractorbeam" in p:
        return "Tractor Beam"
    if "/salvage" in p:
        return "Salvage Module"
    if "nozzle" in p or "refuelling" in p:
        return "Refuel Nozzle"
    if "weapons/ballistic" in p:
        return "Ship Weapon (Ballistic)"
    if "weapons/laser" in p:
        return "Ship Weapon (Energy)"
    if "weapons/distortion" in p:
        return "Ship Weapon (Distortion)"
    if "fpsgear/weapons" in p:
        return "FPS Weapon"
    if "ammo" in p:
        return "Ammo"
    if "armour" in p or "armor" in p:
        return "Armor"
    if "missionitems" in p:
        return "Mission Item"
    return None


def _build_craft_usage_legend(cfg) -> str:
    """Legend block decoding the craft-usage codes, for the top of the Mining
    Compendium. Empty string when the commodity ``usage`` element is disabled
    (no codes appear in tags, so no key is needed). Reflects the active usage
    style (short/med/long) and the config's mapping so user edits carry over."""
    if cfg is None or not getattr(cfg, "elements", None):
        return ""
    usage_el = next((e for e in cfg.elements if e.kind == "usage" and e.enabled), None)
    if usage_el is None or not CRAFT_USAGE_CATEGORIES:
        return ""
    idx = {"short": 0, "med": 1, "long": 2}.get(usage_el.style or "long", 2)
    mapping = getattr(cfg, "class_mapping", None) or {}
    groups: dict[str, list[str]] = {}
    for name, s, m, long, group in CRAFT_USAGE_CATEGORIES:
        variants = mapping.get(name) or DEFAULT_COMMODITY_USAGE_MAPPING.get(name, (s, m, long))
        code = variants[idx] if idx < len(variants) else variants[0]
        groups.setdefault(group, []).append(f"- {code} = {name}")
    parts = ["<EM3>Crafting Tag Key</EM3>"]
    for group in ("Ship Components", "FPS Gear", "Other"):
        rows = groups.get(group)
        if not rows:
            continue
        parts.append("")
        parts.append(f"<EM4>{group}:</EM4>")
        parts.extend(rows)
    return "\\n".join(parts)


def _qd_size_range(sizes: list[int]) -> str:
    """Render a sorted list of quantum-drive sizes as "S3", "S1-S3", or
    "S1, S3" (compact contiguous range, else comma list)."""
    sizes = sorted(set(sizes))
    if len(sizes) == 1:
        return f"S{sizes[0]}"
    if sizes == list(range(sizes[0], sizes[-1] + 1)):
        return f"S{sizes[0]}-S{sizes[-1]}"
    return ", ".join(f"S{s}" for s in sizes)


_QD_SIZE_RE = re.compile(r"quantumdrive/size(\d+)$", re.IGNORECASE)


def _condense_crafted_items(items_list: list[tuple[str, str]]) -> list[str]:
    """Condense crafted items into readable summary lines, grouped by blueprint
    category. Category paths are humanized, quantum-drive size buckets are
    consolidated into one line, and the result is sorted alphabetically."""
    by_cat: dict[str, list[str]] = defaultdict(list)
    for cat, name in items_list:
        by_cat[cat].append(name)
    lines = []
    qd_count = 0
    qd_sizes: list[int] = []
    for cat in sorted(by_cat.keys()):
        names = sorted(set(by_cat[cat]))
        cat = _shown_category(cat, "")
        parts = cat.split("/")
        if "ammo" in cat:
            if len(parts) > 2:
                lines.append(_t("{type} Ammo", type=parts[-1].title()))
            else:
                lines.append(_t("{type} Ammo", type=_t("Ammo")))
            continue
        if "weapons" in cat:
            base_names = set()
            for n in names:
                clean = re.sub(r'\s*"[^"]*"\s*', ' ', n).strip()
                clean = re.sub(r'\s+', ' ', clean)
                base_names.add(clean)
            if len(base_names) <= 3:
                lines.append(", ".join(sorted(base_names)))
            else:
                weapon_type = parts[-1].title().removesuffix("s")   # the folder "weapons" itself
                lines.append(f"{weapon_type}s (" + _t("{count} types", count=len(base_names)) + ")")
            continue
        if "armour" in cat:
            weight = parts[-1].title() if len(parts) > 2 else ""
            armour_type = parts[-2].title() if len(parts) > 2 else _t("Armour")
            if _is_template(armour_type):
                armour_type = weight   # "Chiron (Explorer)", not "(Explorer $Templates)"
            set_names = set()
            for n in names:
                m2 = re.match(r'^([\w-]+(?:\s[\w-]+)?)\s+(?:Arms|Core|Legs|Helmet|Backpack|Suit|Armor)', n)
                if m2:
                    set_names.add(m2.group(1))
                else:
                    set_names.add(n.split()[0] if n else n)
            if len(set_names) <= 3:
                label = ", ".join(sorted(set_names))
            else:
                label = _t("{count} sets", count=len(set_names))
            if weight and armour_type != weight:
                lines.append(f"{label} ({weight} {armour_type})")
            else:
                lines.append(f"{label} ({armour_type})")
            continue
        qd = _QD_SIZE_RE.search(cat)
        if qd:
            qd_count += len(names)
            qd_sizes.append(int(qd.group(1)))
            continue
        lines.append(f"{_humanize_craft_category(cat)}: " + _t("{count} items", count=len(names)))
    if qd_count:
        lines.append(f"{_t('Quantum Drives')}: " + _t("{count} items", count=qd_count) + f" ({_qd_size_range(qd_sizes)})")
    lines.sort(key=str.lower)
    return lines


# Loc keys for items that appear as Collection-mission objectives. These get
# the Collection flag in their commodity tag (#97). Maintained list (the
# authoritative ground truth lives in tests/fixtures/collection_items_
# groundtruth.txt); auto-discovery of these from the DataForge mission graph
# is a planned follow-up so the list stays current as CIG adds items.
COLLECTION_ITEM_KEYS: frozenset[str] = frozenset({
    "Mission_Item_0183", "Mission_Item_0184", "Mission_Item_0186",
    "Mission_Item_0191", "Mission_Item_0192", "Mission_Item_0195",
    "Mission_Item_0214", "harvestable_Armillaria",
    "items_commodities_amiantpod", "items_commodities_amioshiplague",
    "items_commodities_beradom", "items_commodities_carinite",
    "items_commodities_carinite_pure", "items_commodities_carinite_raw",
    "items_commodities_compboard", "items_commodities_decaripod",
    "items_commodities_degnousroot", "items_commodities_dopple",
    "items_commodities_feynmaline", "items_commodities_flareweedstalk",
    "items_commodities_fotiascrub", "items_commodities_freeze",
    "items_commodities_glacosite", "items_commodities_glow",
    "items_commodities_goldenmedmon", "items_commodities_heartofthewoods",
    "items_commodities_jaclium", "items_commodities_jaclium_ore",
    "items_commodities_janalite", "items_commodities_kopionhorn_irradiated",
    "items_commodities_mala", "items_commodities_marokgem",
    "items_commodities_pingala", "items_commodities_pitambu",
    "items_commodities_prota", "items_commodities_rantadung",
    "items_commodities_revenantpod", "items_commodities_sadaryx",
    "items_commodities_saldynium", "items_commodities_saldynium_ore",
    "items_commodities_stonebugshell", "items_commodities_sunsetberry",
    "items_commodities_valakkaregg_irradiated",
    "items_commodities_valakkarfang_adult",
    "items_commodities_valakkarfang_adult_irradiated",
    "items_commodities_valakkarfang_apex_irradiated",
    "items_commodities_valakkarfang_juvenile",
    "items_commodities_valakkarfang_juvenile_irradiated",
    "items_commodities_valakkarpearl_apex_irradiated",
    "items_commodities_valakkarpearl_apex_irradiated_tier1",
    "items_commodities_valakkarpearl_apex_irradiated_tier2",
    "items_commodities_valakkarpearl_apex_irradiated_tier3",
    "items_commodities_valakkarpearl_apex_irradiated_tier4",
    "items_commodities_valakkarpearl_apex_irradiated_tier5",
    "items_commodities_wuotanseed", "items_commodities_yormandi_eye",
    "items_commodities_zip",
})


# Cap the number of craft-usage codes shown inside a commodity *name* tag.
# A commodity that feeds many recipes could otherwise produce a tag like
# ``[CF|QDRV|SHLD|POWR|COOL|RADR|…|Collection]`` long enough to overflow and
# overlap the item name in the in-game Fabricator (#208). Beyond the cap the
# extras collapse to a ``+N`` token; the full, uncapped list still renders in
# the item's description ("BLUEPRINT DATA" section), so no information is lost.
# The cap is the config's usage_max_codes (Tag Builder, #661); this is the
# default it falls back to.
USAGE_TAG_MAX_CODES = USAGE_MAX_CODES_DEFAULT


def _commodity_tag(cfg, *, crafting: bool, collection: bool,
                   usage_keys: "list[str] | None" = None) -> str:
    """Render the commodity name tag for the applicable flags, wrapped in EM4.

    Builds the values dict from which flags apply and lets render_tag honour
    the user's config (element enabled-state, order, separator, style). An
    item that is both crafting and collection yields e.g. ``<EM4>[CF|
    Collection]</EM4>``; a single-flag item drops the empty flag and stays
    ``<EM4>[CF]</EM4>`` / ``<EM4>[Collection]</EM4>``. When *usage_keys* is
    given (the craft-usage categories this commodity feeds) and the config's
    ``usage`` element is enabled, they render between CF and Collection, e.g.
    ``<EM4>[CF|QDRV|SHLD|Collection]</EM4>``. Returns "" when no flag resolves
    (e.g. the user disabled every element)."""
    values: dict[str, str] = {}
    if crafting:
        values["label"] = "Crafting"
    if usage_keys:
        limit = getattr(cfg, "usage_max_codes", USAGE_TAG_MAX_CODES)
        values["usage"] = USAGE_INPUT_SEP.join(cap_usage_codes(usage_keys, limit))
    if collection:
        values["collection"] = "Collection"
    if not values:
        return ""
    if cfg is not None and render_tag is not None:
        tag_str = render_tag(cfg, values)
    else:
        # Defensive fallback when tag_builder isn't importable.
        parts = (["CF"] if crafting else []) + (["Collection"] if collection else [])
        tag_str = "[" + "|".join(parts) + "]" if parts else ""
    return f"<EM4>{tag_str}</EM4>" if tag_str else ""


def _place_commodity_tag(base_name: str, tag: str, cfg) -> str:
    """Combine an item name and its commodity tag per the config's placement
    (prepend = tag before the name, otherwise after). Shared by the crafting
    loop and the collection-only pass so the placement rule lives in one spot."""
    placement = getattr(cfg, "placement", "append") if cfg else "append"
    return join_tag(base_name, tag, placement)


_FPS_ROCK_NAME_PREFIX = "hud_mining_fps_rock_name_"


def _tag_fps_rock_names(out: dict[str, str], loc: dict[str, str],
                        tag_by_name: dict[str, str], cfg) -> None:
    """Tag each ``hud_mining_fps_rock_name_*`` key in *loc* whose text is a
    tagged commodity's name, ignoring case, with that commodity's tag.

    These keys are the names the HUD shows for a hand-mineable gem rock
    before it is fractured (``_1`` Aphorite, ``_2`` Dolivine, ``_3``
    Hadanite). They name no commodity, so the crafting loop never reaches
    them, and a gem rock showed no tag until it broke into commodities.
    *tag_by_name* maps a lowercased commodity name to the tag its name key
    got in the crafting loop.
    """
    for key, base in loc.items():
        if not key.lower().startswith(_FPS_ROCK_NAME_PREFIX) or key in out:
            continue
        tag = tag_by_name.get(base.strip().lower())
        if tag:
            out[key] = _place_commodity_tag(base, tag, cfg)


def _parse_compendium_locations(base_content: str) -> dict:
    """Map a Mining Compendium mineral name (lowercased) to its sorted mining
    locations, parsed from the stock ``Name - loc, loc, ...`` paragraphs.

    Shared by the journal reformat and the individual commodity descriptions so
    both read the same locations from one place (they can't drift). Only
    paragraphs shaped like a mineral entry (short name before the first
    `` - ``, no internal newline) are captured; intro prose is skipped.
    """
    result: dict = {}
    if not base_content:
        return result
    for para in base_content.split("\\n\\n"):
        dash_idx = para.find(" - ")
        name = para[:dash_idx].strip() if dash_idx > 0 else ""
        if dash_idx > 0 and len(name) <= 40 and "\\n" not in para[:dash_idx]:
            locs = sorted(
                (loc_.strip() for loc_ in para[dash_idx + 3:].split(",") if loc_.strip()),
                key=str.lower,
            )
            if locs:
                result[name.lower()] = locs
    return result


def _lookup_commodity_locations(mineral_locations: dict, display: str,
                                internal_name: str):
    """Find a commodity's mining locations by display name, its first word
    (``Aluminium (Ore)`` → ``aluminium``), or internal name — or None."""
    candidates = []
    d = (display or "").strip().lower()
    if d:
        candidates.append(d)
        first = d.split()
        if first:
            candidates.append(first[0])
    if internal_name:
        candidates.append(internal_name.lower())
    for k in candidates:
        if k in mineral_locations:
            return mineral_locations[k]
    return None


# CIG keeps base templates in "$templates" folders, which the crafting
# search and the Order tab leave out, but files real blueprints there too:
# the NDB-26, NDB-28 and NDB-30 repeaters (crafting/vehiclegear/weapons/
# $templates/ballistic) and the Novian crossbows (crafting/fpsgear/weapons/
# $templates), so the Order search could not find them. A template blueprint
# is shown when a blueprint reward pool hands it out (what missions reward)
# or it makes an item in the app's limited-time event list
# (blueprint_meta.MANUAL_BLUEPRINT_ITEMS), under _shown_category's category.
_KEPT_TEMPLATE_ITEMS = frozenset(name.casefold() for name, _type in MANUAL_BLUEPRINT_ITEMS)


def _is_template(category: str) -> bool:
    return "$templates" in category.lower()


def _rewarded_blueprint_refs(
    pool_dir: Path,
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
) -> set[str]:
    """Every blueprint record a reward pool under *pool_dir* names."""
    if not pool_dir.exists():
        return set()
    files = (_index_rglob(xml_path_index, pool_dir, records_dir)
             if xml_path_index is not None and records_dir is not None
             else pool_dir.rglob("*.xml"))
    refs: set[str] = set()
    for xml_file in open_ahead(files):
        try:
            root = _parse_xml_file(xml_file)
        except ET.ParseError:
            continue
        for elem in root.iter("BlueprintReward"):
            ref = elem.get("blueprintRecord", "")
            if ref:
                refs.add(ref)
    return refs


def _shown_category(category: str, stem: str) -> str:
    """The category path the crafting search and the Order tab show a
    blueprint under: its own folder, but never ``$templates`` itself.

    A gun right in ``fpsgear/weapons/$templates`` goes by the kind in its
    file name (``bp_craft_utfl_crossbow_ballistic_01``: crossbow), which is
    what CIG names the other gun folders after; anything else right in a
    ``$templates`` folder goes by the folder above it."""
    folder, _, last = category.rpartition("/")
    if not _is_template(last):
        return category
    words = stem.split("_")   # bp, craft, maker, kind, ...
    if folder == "fpsgear/weapons" and len(words) > 3:
        return f"{folder}/{words[3]}"
    return folder


def _build_crafting_order(
    order_records: list[tuple[str, str, str, dict]],
    uuid_names: dict[str, str],
    stat_names: dict[str, tuple[str, str]],
    loc_index: dict[str, str],
    shown: dict[tuple[str, str], str],
    entity_names: dict[str, str] | None = None,
) -> dict:
    """The SCO Order tab's half of ``crafting_index.json``.

    ``{"blueprints": [{"k": key, "n": item, "c": category, "s": slots,
    "p": picks}], "stats": {stat key: name}, "curves": [{"s": segments,
    "add": bool}]}``. A slot is ``{"n": name, "mat": material key (the
    ``materials`` keys), "u": "scu"|"unit", "q": amount, "min": lowest
    quality, "m": [[stat key, curve index]], "g": pick index}``. Curves are
    shared by index to keep the file small. A same-named variant with the
    same recipe (one per paint, say) is left out, and so is a blueprint
    whose ``(category, item)`` is not in *shown*, which holds the category
    path each goes under.

    Every other blueprint is kept, whatever its materials. A material no
    carryable names is keyed by its uuid: ``item:<uuid>`` for an item cost
    whose entity has a name (written to ``"mnames"``, key to display name,
    since it is no commodity), ``unknown:<uuid>`` otherwise, which the
    drawer shows as an unknown material. Dropping those blueprints hid most
    of the catalogue (NDB-30 among them), which read as an owned-only
    filter.
    """
    curves: list[dict] = []
    curve_index: dict[str, int] = {}
    stats: dict[str, str] = {}
    blueprints: list[dict] = []
    seen: dict[str, set[str]] = defaultdict(set)
    entity_names = entity_names or {}
    mnames: dict[str, str] = {}
    unknown = 0
    for key, category, item_name, facts in order_records:
        shown_category = shown.get((category, item_name))
        if shown_category is None:
            continue
        slots = []
        for raw in facts["slots"]:
            material = uuid_names.get(raw["mat"])
            if material is None:
                item = entity_names.get(raw["mat"], "").strip()
                if item:
                    material = f"{ORDER_ITEM_MATERIAL}{raw['mat']}"
                    mnames[material] = _strip_cig_size_prefix(item)
                else:
                    material = f"{ORDER_UNKNOWN_MATERIAL}{raw['mat']}"
                    unknown += 1
            mods = []
            for mod in raw["mods"]:
                stat = stat_names.get(mod["stat"])
                if stat is None:
                    continue
                stats.setdefault(stat[0], stat[1])
                curve = {"s": mod["s"], "add": mod["add"]}
                curve_key = json.dumps(curve, sort_keys=True)
                if curve_key not in curve_index:
                    curve_index[curve_key] = len(curves)
                    curves.append(curve)
                mods.append([stat[0], curve_index[curve_key]])
            slot = {
                "n": (_craft_loc(loc_index, raw["name"])
                      or _humanize_debug_name(raw["debug"]) or "Slot"),
                "mat": material, "u": raw["u"], "q": raw["q"], "min": raw["min"], "m": mods,
            }
            if "g" in raw:
                slot["g"] = raw["g"]
            slots.append(slot)
        entry = {"k": key, "n": item_name, "c": _humanize_craft_category(shown_category),
                 "s": slots, "p": facts["picks"]}
        same = json.dumps([entry["c"], slots, entry["p"]], sort_keys=True)
        if same in seen[item_name.casefold()]:
            continue
        seen[item_name.casefold()].add(same)
        blueprints.append(entry)
    logger.info(f"Crafting order: {len(blueprints)} blueprints, {len(mnames)} item materials, "
                f"{unknown} slots with a material nothing names")
    blueprints.sort(key=lambda b: (b["n"].casefold(), b["k"]))
    return {"blueprints": blueprints, "stats": dict(sorted(stats.items())), "curves": curves,
            "mnames": dict(sorted(mnames.items()))}


def _is_no_name(name: str) -> bool:
    """A name the loc did not resolve (_render_scitem_lookups keeps the key
    itself, ``item_NameMXOX_...``, when base.ini has no text for it), or the
    game's own placeholder text (the Javelin's cooler)."""
    return (not name or name.startswith("@") or name.lower().startswith("item_name")
            or _is_placeholder_text(name))


def _crafted_item_name(
    root: ET.Element,
    xml_file: Path,
    entity_names: dict[str, str],
    entity_names_by_filename: dict[str, str],
) -> tuple[str, bool]:
    """The display name of the item a blueprint makes, and whether one was
    found. The same chain as the mission blueprint lists
    (:func:`build_blueprint_pool_lookup`): the ``CraftingProcess_Creation``
    entityClass, then the entity file named like the blueprint (CIG ships
    some blueprints ahead of the entity link, so NDB-30 and others went
    unnamed and the Order search could not find them), then the file name
    minus ``bp_craft_``."""
    stem = xml_file.stem.replace("bp_craft_", "")
    for elem in root.iter():
        if _poly_type(elem) == "CraftingProcess_Creation":
            name = entity_names.get(elem.get("entityClass", ""), "")
            if not _is_no_name(name):
                return name, True
            break
    name = entity_names_by_filename.get(stem.lower(), "")
    if not _is_no_name(name):
        return _strip_cig_size_prefix(name), True
    return stem, False


def scan_crafting_blueprints(
    bp_dir: Path,
    carryables_dir: Path,
    entity_names: dict[str, str],
    loc: dict[str, str],
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
    tag_config: "TagConfig | None" = None,
    blueprint_data_header: str = "BLUEPRINT DATA",
    header_em_tag: str = "EM3",
    crafting_index: dict | None = None,
    crafting_order: dict | None = None,
    entity_names_by_filename: dict[str, str] | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    """Scan crafting blueprints and produce commodity + journal entries.

    Returns ``(commodity_out, journal_out)`` — two dicts of localization-key →
    augmented value. The commodity dict carries crafting material annotations
    on commodity names and descriptions; the journal dict carries the Mining
    Compendium augmentation. Both halves are always returned so the dispatcher
    in :func:`main` can unpack the result unconditionally, including when no
    crafting blueprints directory exists in the user's DataForge cache.

    When *crafting_index* is given it is filled with every material's display
    names and the ``[category, item]`` pairs it goes into, for the SCO
    drawer's crafting search (``src/utils/mining_catalog.py``).

    When *crafting_order* is given it is filled with what the SCO Order tab
    needs (:func:`_build_crafting_order`): every blueprint's slots with
    their amounts, lowest qualities and quality ramps, and the stat names.
    """
    import os

    if not bp_dir.exists():
        logger.info("No crafting blueprints directory found")
        return {}, {}

    # Step 1: Read every blueprint once (#522: steps 1 and 3 each
    # used to parse them all): its category, its display name and the
    # material UUIDs it names, collecting those UUIDs as it goes.
    resource_uuids: set[str] = set()
    bp_records: list[tuple[str, str, list[str]]] = []
    # (blueprint key, category, item name, slot facts) for the Order tab.
    order_records: list[tuple[str, str, str, dict]] = []
    # Blueprints whose item has no name (the entity and its file both
    # missed), logged so a tester's log shows why an item's search fails.
    # The search and the Order tab show one only when a reward pool hands it
    # out: the others are parts the game has neither named nor given anyone
    # (the Pioneer's cooler), and read as a code name.
    unnamed: list[str] = []
    entity_names_by_filename = entity_names_by_filename or {}
    # What the search and the Order tab show: each (category, item) pair with
    # the category path it goes under.
    shown: dict[tuple[str, str], str] = {}
    rewarded_refs = _rewarded_blueprint_refs(
        (records_dir / "crafting" if records_dir is not None else bp_dir.parent.parent)
        / "blueprintrewards",
        xml_path_index, records_dir)
    _bp_files = (
        sorted(_index_rglob(xml_path_index, bp_dir, records_dir))
        if xml_path_index is not None and records_dir is not None
        else sorted(bp_dir.rglob("*.xml"))
    )
    for xml_file in open_ahead(_bp_files):
        try:
            root = _parse_xml_file(xml_file)
        except ET.ParseError:
            continue
        rel = xml_file.relative_to(bp_dir)
        category = str(rel.parent).replace(os.sep, "/")
        item_name, named = _crafted_item_name(root, xml_file, entity_names,
                                              entity_names_by_filename)
        if not named:
            unnamed.append(xml_file.stem)
        known = (item_name.casefold() in _KEPT_TEMPLATE_ITEMS if _is_template(category)
                 else named)
        if known or root.get("__ref", "") in rewarded_refs:
            shown[(category, item_name)] = _shown_category(category, xml_file.stem)
        material_uids = _blueprint_material_uids(root)
        for uid in material_uids:
            if uid and uid != "00000000-0000-0000-0000-000000000000":
                resource_uuids.add(uid)
        bp_records.append((category, item_name, material_uids))
        if crafting_order is not None:
            facts = _blueprint_order_facts(root)
            if facts is not None:
                order_records.append((xml_file.stem.lower(), category, item_name, facts))
    logger.info(f"Found {len(resource_uuids)} unique resource UUIDs in blueprints")
    if unnamed:
        logger.info(f"Crafting: {len(unnamed)} blueprints with no item name, left out of the "
                    f"search unless a reward gives them, e.g. {', '.join(unnamed[:5])}")

    # Step 2: Resolve UUIDs to commodity names via carryables
    uuid_names = _build_uuid_to_commodity(resource_uuids, carryables_dir, xml_path_index=xml_path_index, records_dir=records_dir)
    logger.info(f"Resolved {len(uuid_names)} resource UUIDs to commodity names")

    # Step 3: Build the commodity → crafted items map from the blueprints
    # read in step 1, in the same (sorted) order.
    commodity_items: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for category, item_name, material_uids in bp_records:
        materials: set[str] = set()
        for uid in material_uids:
            if uid in uuid_names:
                materials.add(uuid_names[uid])
        # Sorted, so each material is first met in the same place on every
        # run: crafting_index.json keeps that order, and a set's order changes
        # with each run's string hashing (#522 review).
        for mat in sorted(materials):
            commodity_items[mat].append((category, item_name))

    # Sanity-check that the localization dict actually carries commodity keys.
    # Hitting 0 here almost always means base.ini is stale (missing modern
    # commodity strings) — surfacing that in the log beats silently writing an
    # empty enhancements file.
    # The items_commodities_* keys every loc lookup below scans, lowercased
    # once (#522).
    commodity_keys = _commodity_loc_keys(loc)
    if crafting_index is not None:
        for commodity, pairs_ in commodity_items.items():
            names = sorted({
                loc[name_key].strip()
                for name_key, _desc in _discover_commodity_loc_pairs(commodity, loc, commodity_keys)
                if loc.get(name_key, "").strip()
            }, key=lambda n: (len(n), n))   # shortest first; ties by name, not hash order
            crafting_index[commodity] = {
                "names": names,
                "items": sorted({(_humanize_craft_category(shown[pair]), pair[1])
                                 for pair in pairs_ if pair in shown}),
            }

    if crafting_order is not None:
        loc_index = _craft_loc_index(loc)
        props_dir = (records_dir / "crafting" / "craftedproperties" if records_dir is not None
                     else bp_dir.parent.parent / "craftedproperties")
        stat_names = _crafted_property_names(props_dir, loc_index, xml_path_index, records_dir)
        crafting_order.update(
            _build_crafting_order(order_records, uuid_names, stat_names, loc_index,
                                  shown, entity_names))

    logger.info(
        f"Crafting: {len(commodity_items)} commodities discovered from blueprints; "
        f"{len(commodity_keys)} items_commodities_* keys in loc"
    )

    # Build commodity output via dynamic loc discovery — no hardcoded key map.
    # Each commodity stem (iron, hephaestanite, …) pulls every matching loc
    # variant (refined, _ore, _raw, etc.) so the freight-elevator view tags
    # every form the player might see.
    # Mining locations per mineral, parsed once from the Compendium so each
    # commodity description can carry a "Locations:" section like the journal.
    mineral_locations = _parse_compendium_locations(
        loc.get("Journal_General_Mining_Compendium_Content", "")
    )

    out: dict[str, str] = {}
    tag_by_name: dict[str, str] = {}   # lowercased commodity name -> its tag
    skipped_no_loc: list[str] = []
    for commodity in sorted(commodity_items.keys()):
        pairs = _discover_commodity_loc_pairs(commodity, loc, commodity_keys)
        if not pairs:
            skipped_no_loc.append(commodity)
            continue
        condensed = _condense_crafted_items(commodity_items[commodity])
        bp_block = "\\n".join(f"- {line}" for line in condensed)
        enhancements_block = f"<{header_em_tag}>{blueprint_data_header}</{header_em_tag}>\\n{bp_block}"
        # Craft-usage categories this commodity feeds (for the usage tag element).
        usage_keys = sorted({
            k for cat, _ in commodity_items[commodity] if (k := _craft_usage_key(cat))
        })

        for name_key, desc_key in pairs:
            base_name = loc.get(name_key, "")
            if base_name and name_key not in out:
                cfg = tag_config or DEFAULT_TAG_CONFIGS.get("commodities")
                # Crafting commodity; also flag Collection if it's a
                # Collection-mission objective → "[CF|Collection]" (#97).
                tag = _commodity_tag(
                    cfg, crafting=True, collection=name_key in COLLECTION_ITEM_KEYS,
                    usage_keys=usage_keys,
                )
                out[name_key] = _place_commodity_tag(base_name, tag, cfg) if tag else base_name
                if tag:
                    tag_by_name.setdefault(base_name.strip().lower(), tag)

            base_desc = loc.get(desc_key, "")
            if base_desc and desc_key not in out:
                # Structured sections after the base description: a "Locations:"
                # block (mineable commodities only) then the BLUEPRINT DATA
                # block. Blue subheaders + dash bullets mirror the journal.
                sections = []
                loc_list = _lookup_commodity_locations(mineral_locations, base_name, commodity)
                if loc_list:
                    loc_block = (f"<{header_em_tag}>{_t('Locations')}:</{header_em_tag}>\\n"
                                 + "\\n".join(f"- {loc_}" for loc_ in loc_list))
                    sections.append(loc_block)
                sections.append(enhancements_block)
                out[desc_key] = f"{base_desc}\\n\\n" + "\\n\\n".join(sections)

    # A gem rock not yet fractured shows its HUD name, not its commodity
    # name, so give those names the commodity's tag too.
    _tag_fps_rock_names(out, loc, tag_by_name, tag_config or DEFAULT_TAG_CONFIGS.get("commodities"))

    if skipped_no_loc:
        logger.warning(
            f"Crafting: {len(skipped_no_loc)} commodities had no matching loc keys "
            f"(first few: {', '.join(skipped_no_loc[:8])})"
        )
    logger.info(f"Crafting: {len(out)} commodity entries augmented from {len(commodity_items)} commodities")

    # Collection-only items: Collection-mission objectives that are NOT
    # crafting materials (so the loop above never touched them). Tag them with
    # the Collection flag alone, e.g. "[Collection]" (#97).
    cfg = tag_config or DEFAULT_TAG_CONFIGS.get("commodities")
    collection_only = 0
    for name_key in COLLECTION_ITEM_KEYS:
        if name_key in out:
            continue
        base_name = loc.get(name_key, "")
        if not base_name:
            continue
        tag = _commodity_tag(cfg, crafting=False, collection=True)
        if not tag:
            continue
        out[name_key] = _place_commodity_tag(base_name, tag, cfg)
        collection_only += 1
    if collection_only:
        logger.info(f"Collection: {collection_only} collection-only items tagged")

    # Build journal output (separate dict for independent toggling)
    out_journal: dict[str, str] = {}
    journal_title_key = "Journal_General_Mining_Compendium_Title"
    journal_content_key = "Journal_General_Mining_Compendium_Content"
    base_title = loc.get(journal_title_key, "")
    base_content = loc.get(journal_content_key, "")

    if base_title and base_content:
        out_journal[journal_title_key] = f"{base_title} <EM4>[SmC]</EM4>"

        # Build lookup keyed by every name a Compendium line might use:
        # the internal CIG name (american-spelling: ``aluminum_ore``) plus
        # the localized display name from loc (CIG mixes british spelling
        # in display text: ``Aluminium``). Adding the first-word stem
        # ("Aluminium" from "Aluminium Ore") catches Compendium lines that
        # use a bare mineral name even when loc only carries the +-Ore form.
        # Without this, minerals whose internal stem and display spelling
        # diverge (most prominently aluminum/aluminium) silently lose their
        # crafting block.
        mineral_crafting: dict[str, list[str]] = {}
        for internal_name, items in commodity_items.items():
            condensed = _condense_crafted_items(items)
            if not condensed:
                continue
            lookup_keys: set[str] = {internal_name.lower()}
            mineral_pairs = _discover_commodity_loc_pairs(internal_name, loc, commodity_keys)
            for name_key, _desc_key in mineral_pairs:
                display = loc.get(name_key, "").strip().lower()
                if not display:
                    continue
                lookup_keys.add(display)
                first_word = display.split()[0] if display.split() else ""
                if first_word:
                    lookup_keys.add(first_word)
            for k in lookup_keys:
                # setdefault — first writer wins on collisions (e.g. "iron"
                # arriving from both raw and ore variants), which is fine
                # since either crafting list is representative.
                mineral_crafting.setdefault(k, condensed)

        # Reformat each mineral entry from the stock one-line "Name - loc, loc"
        # into a structured block: underlined (EM3) name header, a
        # "Base Resource Signature: <value>" line when MINEABLE_RS_VALUES has
        # a confirmed number for this ore (silently omitted otherwise — see
        # that table's docstring for which ores are covered), a blue (EM4)
        # "Locations:" subheader with one dash-bulleted location per line
        # (alphabetized), and, when the mineral feeds crafting, a blue "Used To
        # Craft:" subheader with one dash-bulleted item per line (alphabetized).
        # Intro prose and any non-mineral paragraph pass through untouched.
        paras = base_content.split("\\n\\n")
        augmented_lines = []
        rs_ores_tagged = 0
        for para in paras:
            dash_idx = para.find(" - ")
            name = para[:dash_idx].strip() if dash_idx > 0 else ""
            locations = mineral_locations.get(name.lower()) if name else None
            if locations is not None:
                block = [f"<EM3>{name}</EM3>", ""]
                ore_key = _MINING_COMPENDIUM_ORE_ALIASES.get(name.lower(), name.lower())
                rs_value = MINEABLE_RS_VALUES.get(ore_key)
                if rs_value is not None:
                    block += [f"{_t('Base Resource Signature')}: <EM4>{rs_value}</EM4>", ""]
                    rs_ores_tagged += 1
                block += [f"<EM4>{_t('Locations')}:</EM4>"]
                block += [f"- {loc_}" for loc_ in locations]
                craft = mineral_crafting.get(name.lower())
                if craft:
                    block += ["", f"<EM4>{_t('Used To Craft')}:</EM4>"]
                    block += [f"- {item}" for item in craft]
                augmented_lines.append("\\n".join(block))
            else:
                augmented_lines.append(para)

        # Prepend the craft-usage code legend when the usage tag element is on
        # (otherwise no codes appear in commodity tags, so no key is needed).
        legend = _build_craft_usage_legend(tag_config or DEFAULT_TAG_CONFIGS.get("commodities"))
        if legend:
            augmented_lines.insert(0, legend)

        out_journal[journal_content_key] = "\\n\\n".join(augmented_lines)
        logger.info(
            f"Journal: augmented Mining Compendium with crafting data for {len(mineral_crafting)} minerals, "
            f"base RS for {rs_ores_tagged} minerals"
        )

    return out, out_journal


def enhancements_weapon(root: ET.Element, ammo_lookup: dict[str, ET.Element],
                 loc: dict | None = None,
                 magazine_lookup: dict[str, tuple[str, str]] | None = None) -> str:
    """Ship or FPS weapon stats."""
    fr    = _fire_rate(root)
    modes = _fire_modes(root, loc)
    pwr   = _find_resource(root, "Power")

    # Component health / signatures / heat
    comp_hp  = _attr(root, "SHealthComponentParams", "Health")
    em_sig   = _attr(root, "EMSignature", "nominalSignature")
    ir_sig   = _attr(root, "IRSignature", "nominalSignature")
    overheat = _attr(root, "itemResourceParams", "overheatTemperature")

    # Weight (mass from physics controller)
    weight = None
    for elem in root.iter():
        pt = _poly_type(elem)
        if "RigidPhysics" in pt or "StaticPhysics" in pt:
            mass_val = elem.get("Mass")
            if mass_val:
                try:
                    weight = float(mass_val)
                except ValueError:
                    pass
            break

    # Pellet count (shotguns fire multiple pellets per shot)
    pellet_count = 1
    for elem in root.iter():
        if "SProjectileLauncher" in _poly_type(elem):
            try:
                pc = int(elem.get("pelletCount", "1"))
                if pc > 1:
                    pellet_count = pc
            except ValueError:
                pass
            break

    # Ammo damage — look up the ammo record by GUID
    ammo_container = _find(root, "SAmmoContainerComponentParams")
    ammo_record_id = ammo_container.get("ammoParamsRecord") if ammo_container is not None else None
    capacity = None

    # Fallback: for FPS weapons without inline ammo container, follow the magazine port chain
    if not ammo_record_id or ammo_record_id == "00000000-0000-0000-0000-000000000000":
        if magazine_lookup:
            for elem in root.iter():
                port_name = elem.get("itemPortName", "")
                entity_class = elem.get("entityClassName", "")
                if "magazine" in port_name.lower() and entity_class:
                    mag_info = magazine_lookup.get(entity_class)
                    if mag_info:
                        ammo_record_id, mag_capacity = mag_info
                        if mag_capacity:
                            capacity = mag_capacity
                    break

    total_dmg = breakdown = proj_speed = proj_lifetime = None
    dps = None
    ammo_root = None
    dmg_drop_min_dist = dmg_drop_per_m = dmg_drop_min = None
    if ammo_record_id and ammo_record_id != "00000000-0000-0000-0000-000000000000":
        ammo_root = ammo_lookup.get(ammo_record_id)
        if ammo_root is not None:
            total_dmg, breakdown = _ammo_damage_breakdown(ammo_root)
            # Multiply by pellet count for shotguns
            if pellet_count > 1 and total_dmg:
                total_dmg *= pellet_count
                breakdown = {k: v * pellet_count for k, v in breakdown.items()}
            # Try multiple field names for projectile speed (varies by ammo type)
            proj_speed = (ammo_root.get("speed") or
                         ammo_root.get("velocity") or
                         ammo_root.get("projectileSpeed") or
                         ammo_root.get("initialSpeed"))
            # Try multiple field names for lifetime
            proj_lifetime = (ammo_root.get("lifetime") or
                           ammo_root.get("projectileLifetime") or
                           ammo_root.get("maxLifetime"))
            if total_dmg and fr:
                try:
                    dps = total_dmg * float(fr) / 60.0
                except ValueError:
                    pass

            # Damage drop-off parameters
            for elem in ammo_root.iter():
                tag = elem.tag
                if tag == "damageDropMinDistance":
                    for d in elem:
                        if _poly_type(d) == "DamageInfo" or "DamageInfo" in d.tag:
                            try:
                                dmg_drop_min_dist = float(d.get("DamagePhysical", 0)) + float(d.get("DamageEnergy", 0))
                            except ValueError:
                                pass
                elif tag == "damageDropPerMeter":
                    for d in elem:
                        if _poly_type(d) == "DamageInfo" or "DamageInfo" in d.tag:
                            try:
                                dmg_drop_per_m = float(d.get("DamagePhysical", 0)) + float(d.get("DamageEnergy", 0))
                            except ValueError:
                                pass
                elif tag == "damageDropMinDamage":
                    for d in elem:
                        if _poly_type(d) == "DamageInfo" or "DamageInfo" in d.tag:
                            try:
                                dmg_drop_min = float(d.get("DamagePhysical", 0)) + float(d.get("DamageEnergy", 0))
                            except ValueError:
                                pass

    # Capacity: energy weapons use regen pool; ballistic use fixed container
    regen    = _find(root, "SWeaponRegenConsumerParams")
    regen_rate = regen_cooldown = regen_cost = None
    if regen is not None:
        if not capacity:
            capacity = regen.get("maxAmmoLoad")
        regen_rate    = regen.get("requestedRegenPerSec")
        regen_cooldown = regen.get("regenerationCooldown")
        regen_cost    = regen.get("regenerationCostPerBullet")
    elif ammo_container is not None and not capacity:
        capacity = ammo_container.get("maxAmmoCount")

    lines = []
    if weight is not None and weight > 0:
        lines.append(f"{_t('Weight')}: {weight:.1f} kg")
    if fr:
        lines.append(f"{_t('Fire Rate')}: {_fmt(fr, ' RPM')}")
    if modes:
        lines.append(f"{_t('Fire Modes')}: {' / '.join(modes)}")

    # Damage line with per-type breakdown
    if total_dmg is not None and total_dmg > 0:
        type_str = ""
        if breakdown and len(breakdown) == 1:
            type_str = f" ({_t(list(breakdown.keys())[0])})"
        elif breakdown and len(breakdown) > 1:
            type_str = " (" + " / ".join(f"{_t(lbl)}: {v:.1f}" for lbl, v in breakdown.items()) + ")"
        pellet_str = f" x{pellet_count}" if pellet_count > 1 else ""
        dmg_part = f"{_t('Alpha Dmg')}: {_fmt(total_dmg, '', 1)}{pellet_str}{type_str}"
        dps_part = f"{_t('DPS')}: {_fmt(dps, '', 1)}" if dps else ""
        lines.append("  |  ".join(p for p in [dmg_part, dps_part] if p))

    if capacity:
        lines.append(f"{_t('Ammo')}: {_fmt(capacity)}")
    if regen_rate or regen_cooldown:
        parts = []
        if regen_rate:    parts.append(f"{_t('Regen')}: {_fmt(regen_rate)}/s")
        if regen_cooldown: parts.append(f"{_t('Cooldown')}: {_fmt(regen_cooldown, 's', 1)}")
        if regen_cost:    parts.append(f"{_t('Cost/Shot')}: {_fmt(regen_cost)}")
        lines.append("  |  ".join(parts))
    if proj_speed is not None:
        try:
            speed_f = float(proj_speed)
            lifetime_f = float(proj_lifetime)
            rng_m = speed_f * lifetime_f
            # FPS weapons get "Absolute Range" (clearer in-context — these
            # values are the projectile despawn distance, not effective
            # range); ship weapons keep "Range" since the field has been
            # stable there for releases. magazine_lookup is the FPS
            # discriminator — only the FPS callsite passes it.
            range_label = _t("Absolute Range") if magazine_lookup is not None else _t("Range")
            if rng_m >= 1000:
                lines.append(f"{_t('Velocity')}: {_fmt(proj_speed, ' m/s')}  |  {range_label}: {rng_m / 1000:,.1f} km")
            else:
                lines.append(f"{_t('Velocity')}: {_fmt(proj_speed, ' m/s')}  |  {range_label}: {rng_m:,.0f} m")
        except (TypeError, ValueError):
            pass

    # Damage drop-off
    if dmg_drop_min_dist is not None and dmg_drop_min_dist > 0:
        drop_parts = [f"{_t('Full Dmg to')}: {dmg_drop_min_dist:.0f} m"]
        if dmg_drop_per_m is not None and dmg_drop_per_m > 0:
            drop_parts.append(f"{_t('Drop')}: -{dmg_drop_per_m:.2f}/m")
        if dmg_drop_min is not None and dmg_drop_min > 0:
            drop_parts.append(f"{_t('Min Dmg')}: {dmg_drop_min:.1f}")
        lines.append("  |  ".join(drop_parts))

    if pwr:
        lines.append(f"{_t('Power Draw')}: {_fmt(pwr, ' PU/s')}")
    if comp_hp is not None:
        lines.append(f"{_t('Component HP')}: {_fmt(comp_hp)}")
    if em_sig is not None or ir_sig is not None:
        parts = []
        if em_sig is not None: parts.append(f"{_t('EM')}: {_fmt(em_sig)}")
        if ir_sig is not None: parts.append(f"{_t('IR')}: {_fmt(ir_sig)}")
        lines.append("Signatures:  " + "  |  ".join(parts))
    # Overheat temp is meaningful for ship weapons but not surfaced in-game
    # for FPS weapons; skip it on the FPS path (magazine_lookup is the FPS
    # discriminator — only the FPS callsite passes it).
    if overheat is not None and magazine_lookup is None:
        try:
            if float(overheat) < _OVERHEAT_PLACEHOLDER:
                lines.append(f"{_t('Overheat Temp')}: {_fmt(overheat, 'K')}")
        except (ValueError, TypeError):
            lines.append(f"{_t('Overheat Temp')}: {_fmt(overheat, 'K')}")
    return "\\n".join(lines)


# ── Ship enhancements (DataForge-based) ──────────────────────────────────────────────

def _extract_item_size(cls: str) -> str | None:
    """Extract size code from entity class name, e.g. 'SHLD_ASAS_S01_Shimmer_SCItem' → 'S1'."""
    m = re.search(r'_S0*(\d+)_', cls)
    return f"S{int(m.group(1))}" if m else None


def _loadout_summary(root: ET.Element) -> tuple[str, str]:
    """Parse SEntityComponentDefaultLoadoutParams and return (weapons_line, core_line).

    Only iterates TOP-LEVEL ship hardpoints (not nested sub-items inside turrets or
    mounted equipment) to avoid double-counting turret weapon slots as ship guns.

    Gun detection handles two naming conventions:
    - Avenger-style fixed slot: hardpoint_weapon_gun_class1_*  (size in port name)
    - Connie-style gimbal/fixed mount: hardpoint_weapon_* with Mount_Gimbal_S3 entity
      → size extracted from mount entity class name (Mount_Gimbal_S3 → S3)
    """
    guns:    list[tuple[str, bool]] = []   # (size_str, filled)
    turrets: list[tuple[str, bool]] = []
    mracks:  list[tuple[str, bool]] = []
    shields: list[str] = []               # size strings for filled slots
    powers:  list[str] = []
    coolers: list[str] = []
    qd:      list[str] = []

    # Only process direct children of the top-level loadout entries element
    # to avoid counting nested sub-weapon slots inside turrets/mounts
    comp = _find(root, "SEntityComponentDefaultLoadoutParams")
    if comp is None:
        return "", ""
    top_entries = comp.find(".//entries")
    if top_entries is None:
        return "", ""

    for entry in top_entries:
        if entry.tag != "SItemPortLoadoutEntryParams":
            continue
        port = entry.get("itemPortName", "").lower()
        cls  = entry.get("entityClassName", "")

        if "controller" in port:
            continue

        # Size: _classN in port name (Avenger-style), or _S0N_ in entity class name
        sz = None
        m = re.search(r'_class_?(\d+)', port)
        if m:
            sz = f"S{int(m.group(1))}"
        elif cls:
            sz = _extract_item_size(cls)

        # Gimbal/fixed mount → counts as a gun slot; size from the mount entity (Mount_Gimbal_S3)
        if cls.startswith("Mount_Gimbal_") or cls.startswith("Mount_Fixed_"):
            guns.append((sz or "?", True))   # mount exists = slot is equipped
        # Avenger-style bare gun slot (may be empty)
        elif "weapon_gun" in port:
            guns.append((sz or "?", bool(cls)))
        elif "turret" in port and cls:
            turrets.append((sz or "?", bool(cls)))
        elif "missilerack" in port or "missilelauncher" in port:
            if cls:
                mracks.append((sz or "?", True))
        elif "shield_generator" in port and cls:
            shields.append(sz or "?")
        elif ("power_plant" in port or "powerplant" in port) and cls:
            powers.append(sz or "?")
        elif "cooler" in port and cls:
            coolers.append(sz or "?")
        elif "quantum_drive" in port and "fuel" not in port and cls:
            qd.append(sz or "?")

    def summarize_slots(slots: list[tuple[str, bool]]) -> str:
        counts: dict = {}
        for sz, filled in slots:
            key = (sz, filled)
            counts[key] = counts.get(key, 0) + 1
        parts = []
        for (sz, filled), cnt in sorted(counts.items()):
            suffix = "" if filled else f" ({_t('empty')})"
            if sz == "?":
                # Unknown size: show just count (e.g. turrets with no size info)
                parts.append(str(cnt))
            else:
                n = f"{cnt}× " if cnt > 1 else ""
                parts.append(f"{n}{sz}{suffix}")
        return "  ".join(p for p in parts if p)

    def summarize_items(sizes: list[str]) -> str:
        counts: dict = {}
        for sz in sizes:
            counts[sz] = counts.get(sz, 0) + 1
        parts = []
        for sz, cnt in sorted(counts.items()):
            n = f"{cnt}× " if cnt > 1 else ""
            parts.append(f"{n}{sz}")
        return "  ".join(parts)

    weapon_parts = []
    if guns:
        weapon_parts.append(f"{_t('Guns')}: {summarize_slots(guns)}")
    if turrets:
        weapon_parts.append(f"{_t('Turrets')}: {summarize_slots(turrets)}")
    if mracks:
        weapon_parts.append(f"{_t('MRacks')}: {summarize_slots(mracks)}")

    core_parts = []
    if shields:
        core_parts.append(f"{_t('Shields')}: {summarize_items(shields)}")
    if coolers:
        core_parts.append(f"{_t('Coolers')}: {summarize_items(coolers)}")
    if powers:
        core_parts.append(f"{_t('Power')}: {summarize_items(powers)}")
    if qd:
        core_parts.append(f"{_t('QD')}: {summarize_items(qd)}")

    return "  |  ".join(weapon_parts), "  |  ".join(core_parts)


def build_controller_lookup(controller_dir: Path) -> dict[str, tuple]:
    """Build lookup: ship_class_lower → the flight controller's stats
    (:func:`_controller_flight_stats`).

    Controller files are named 'controller_flight_{ship_class}.xml'.
    Blade/variant controllers (with '_flight_' in the class suffix) are
    included so each spaceship entity can find its exact match.

    The values are the few attributes the ship stats read, not the XML
    root (#522). The lookup is built on every run, not pickled per
    DataForge build: DataForge patches are applied again before every
    generation without a re-extraction, and a pickle would keep a patched
    controller's old values until the next extraction.
    """
    lookup: dict[str, tuple] = {}
    if not controller_dir.exists():
        logger.warning(f"Controller dir not found: {controller_dir}")
        return lookup
    for xml_file in open_ahead(list(controller_dir.glob("controller_flight_*.xml"))):
        ship_class = xml_file.stem[len("controller_flight_"):]
        try:
            root = _parse_xml_file(xml_file)
            lookup[ship_class.lower()] = _controller_flight_stats(root)
        except ET.ParseError:
            pass
    return lookup


def _controller_flight_stats(controller_root: ET.Element) -> tuple:
    """Read what enhancements_ship_dataforge shows from a flight controller:
    ``(scmSpeed, maxSpeed, boostSpeedForward, boostSpeedBackward, pitch,
    roll, yaw)`` as the raw attribute strings, None where absent. The
    first four come from the first IFCSParams, the rates from the first
    SIFCSSpeedProfile's angularVelocity x/y/z."""
    scm = max_spd = boost_fwd = boost_bwd = None
    pitch = roll = yaw = None
    ifcs = _find(controller_root, "IFCSParams")
    if ifcs is not None:
        scm       = ifcs.get("scmSpeed")
        max_spd   = ifcs.get("maxSpeed")
        boost_fwd = ifcs.get("boostSpeedForward")
        boost_bwd = ifcs.get("boostSpeedBackward")
    sp = _find_by_type(controller_root, "SIFCSSpeedProfile")
    if sp is not None:
        av = sp.find("angularVelocity")
        if av is not None:
            pitch = av.get("x")   # pitch rate °/s
            roll  = av.get("y")   # roll rate  °/s
            yaw   = av.get("z")   # yaw rate   °/s
    return scm, max_spd, boost_fwd, boost_bwd, pitch, roll, yaw


def build_armor_lookup(armor_dir: Path) -> dict[str, tuple]:
    """Build lookup: armor_class_lower → the armour's stats
    (:func:`_armor_stats`).

    Armor files live at entities/scitem/ships/armor/*.xml and each has a root
    tag of the form 'EntityClassDefinition.ARMR_<MFR>_<ShipName>'. Ships
    reference them by entityClassName on an SItemPortLoadoutEntryParams with
    itemPortName='hardpoint_armour', so we index by the ClassName part
    lowercased for case-insensitive matching.

    The values are the attributes _armor_stats_block formats, not the XML
    root (#522). The formatting stays in enhancements_ship_dataforge,
    so a value it cannot format still fails that one ship, as before. Built
    on every run, not pickled, for the same reason as build_controller_lookup:
    DataForge patches are applied again before every generation without a
    re-extraction.
    """
    lookup: dict[str, tuple] = {}
    if not armor_dir.exists():
        return lookup
    for xml_file in open_ahead(list(armor_dir.glob("*.xml"))):
        try:
            root = _parse_xml_file(xml_file)
        except ET.ParseError:
            continue
        tag = root.tag
        class_name = tag.split(".", 1)[1] if "." in tag else xml_file.stem
        lookup[class_name.lower()] = _armor_stats(root)
    return lookup


_ARMOR_DAMAGE_KEYS = ("DamagePhysical", "DamageEnergy", "DamageDistortion", "DamageThermal")


def _armor_stats(armor_root: ET.Element) -> tuple:
    """Read what :func:`_armor_stats_block` formats from a ship armor
    record: ``(Health, damage multipliers, deflection values)``, where each
    of the last two is a (physical, energy, distortion, thermal) tuple of
    raw attribute strings, or None when its element is missing."""
    health = _attr(armor_root, "SHealthComponentParams", "Health")
    multipliers = None
    dm = _find(armor_root, "damageMultiplier")
    if dm is not None:
        di = dm.find("DamageInfo")
        if di is not None:
            multipliers = tuple(di.get(k) for k in _ARMOR_DAMAGE_KEYS)
    deflection = None
    ad = _find(armor_root, "armorDeflection")
    if ad is not None:
        dv = ad.find("deflectionValue")
        if dv is not None:
            deflection = tuple(dv.get(k) for k in _ARMOR_DAMAGE_KEYS)
    return health, multipliers, deflection


def _armor_stats_block(armor_stats: tuple) -> str:
    """Format a ship armor record's stats (:func:`_armor_stats`) into stat
    lines (Health, Dmg Mult, Deflect).

    Returns lines already joined by the escaped '\\n' that the ini output
    layer uses (same convention as the rest of enhancements_ship_dataforge).
    """
    health, multipliers, deflection = armor_stats
    lines: list[str] = []

    if health is not None:
        lines.append(f"{_t('Armor HP')}: {_fmt(health)}")

    if multipliers is not None:
        p, e, d, t = multipliers
        if any(v is not None for v in (p, e, d, t)):
            lines.append(
                f"{_t('Dmg Mult')}: P {_fmt(p, 'x', 2)}  |  E {_fmt(e, 'x', 2)}"
                f"  |  D {_fmt(d, 'x', 2)}  |  T {_fmt(t, 'x', 2)}"
            )

    if deflection is not None:
        p, e, d, t = deflection
        if any(v is not None for v in (p, e, d, t)):
            lines.append(
                f"{_t('Deflect')}: P {_fmt(p)}  |  E {_fmt(e)}  |  D {_fmt(d)}  |  T {_fmt(t)}"
            )

    return "\\n".join(lines)


# ── Earnable ship name overrides ─────────────────────────────────────────────
# One-off vehicle_Name* renames for ships only earnable in-game (exec hangar
# PYX ships and Wikelo WIK ships), where CIG's loc key doesn't distinguish the
# variant from the pledge-store version. Applied at write time when the
# "Standardize earnable ship names" option is enabled.
# Empty-string values are placeholders and are skipped — they won't overwrite
# the existing name.
EARNABLE_SHIP_NAME_OVERRIDES: dict[str, str] = {
    "vehicle_NameANVL_Hornet_F7A_Mk2_PYAM_Exec":             "Anvil F7A Hornet Mk II PYX",
    "vehicle_NameDRAK_Cutlass_Black_PYAM_Exec":               "Drake Cutlass Black PYX",
    "vehicle_NameRSI_Meteor_Collector_Military":               "RSI Meteor Collector Military PYX",
    "vehicle_NameANVL_Lightning_F8C_PYAM_Exec":               "Anvil F8C Lightning PYX",
    "vehicle_NameDRAK_Corsair_PYAM_Exec":                     "Drake Corsair PYX",
    "vehicle_NameGAMA_Syulen_PYAM_Exec":                      "Gama Syulen PYX",
    "TheCollector_ShipMod_MISC_Fortune_VehicleName":          "MISC Fortune WIK",
    "TheCollector_ShipMod_MRAI_GuardianQI_VehicleName":       "Mirai Guardian QI WIK",
    "TheCollector_ShipMod_MRAI_Pulse_VehicleName":            "Mirai Pulse WIK",
    "TheCollector_ShipMod_URSA_Medivac_VehicleName":          "RSI Ursa Medivac WIK",
    "TheCollector_ShipMod_XIAN_Nox_VehicleName":              "Aopoa Nox WIK",
    "vehicle_NameCRUS_Spirit_C1_Collector_Civilian":           "Crusader C1 Spirit WIK",
    "vehicle_NameRSI_Polaris_Collector_Military":              "RSI Polaris WIK",
    "vehicle_NameAEGS_Firebird_Collector_Milt":                "Aegis Sabre Firebird WIK War",
    "vehicle_NameAEGS_Idris_P_Collector_Military":             "Aegis Idris-P WIK War",
    "vehicle_NameANVL_Asgard_Collector_Military":              "",  # placeholder — skipped
    "vehicle_NameANVL_Lightning_F8C_Collector_Military":       "Anvil F8C Lightning WIK War",
    "vehicle_NameCRUS_Starfighter_Inferno_Collector_Military": "Crusader Ares Star Fighter Inferno WIK War",
    "vehicle_NameCRUS_Starlifter_A2_Collector_Military":       "Crusader A2 Hercules Starlifter WIK War",
    "vehicle_NameKRIG_L21_Wolf_Collector_Military":            "Kruger L-21 Wolf WIK War",
    "vehicle_NameKRIG_L22_Alpha_Wolf_Collector_Military":      "Kruger L-22 Alpha Wolf WIK War",
    "vehicle_NameMISC_Starlancer_TAC_Collector_Military":      "MISC Starlancer TAC WIK War",
    "vehicle_NameMRAI_Guardian_Collector_Military":            "Mirai Guardian WIK War",
    "vehicle_NameMRAI_Guardian_MX_Collector_Military":         "Mirai Guardian MX WIK War",
    "vehicle_NameRSI_Constellation_Taurus_Collector_Military": "RSI Constellation Taurus WIK War",
    "vehicle_NameANVL_Lightning_F8C_Collector_Stealth":        "Anvil F8C Lightning WIK Stealth",
    "vehicle_NameCRUS_Starfighter_Ion_Collector_Stealth":      "Crusader Ares Star Fighter Ion WIK Stealth",
    "vehicle_NameKRIG_L21_Wolf_Collector_Stealth":             "Kruger L-21 Wolf WIK Stealth",
    "vehicle_NameRSI_Apollo_Triage_Collector_Stealth":         "RSI Apollo Triage WIK Stealth",
    "vehicle_NameRSI_Meteor_Collector_Stealth":                "RSI Meteor WIK Stealth",
    "vehicle_NameRSI_Scorpius_Collector_Stealth":              "RSI Scorpius WIK Stealth",
    "vehicle_NameARGO_RAFT_Collector_Indust":                  "Argo RAFT WIK Work",
    "vehicle_NameCRUS_Intrepid_Collector_Indust":              "Crusader Intrepid WIK Work",
    "vehicle_NameDRAK_Golem_Collector_Indust":                 "Drake Golem WIK Work",
    "vehicle_NameESPR_Prowler_Utility_Collector_Indust":       "Prowler Utility WIK Work",
    "vehicle_NameMISC_Prospector_Collector_Indust":            "MISC Prospector WIK Work",
    "vehicle_NameMISC_Starlancer_MAX_Collector_Indust":        "MISC Starlancer MAX WIK Work",
    "vehicle_NameRSI_Zeus_CL_Collector_Indust":                "RSI Zeus Mk II CL WIK Work",
    "vehicle_NameRSI_Zeus_ES_Collector_Indust":                "RSI Zeus Mk II ES WIK Work",
}


def enhancements_ship_dataforge(
    root: ET.Element,
    controller_stats: tuple | None,
    loc: dict | None = None,
    armor_lookup: dict[str, tuple] | None = None,
) -> str:
    """Generate stats block for a spaceship from DataForge entity + flight controller.

    *controller_stats* is the ship's build_controller_lookup value
    (:func:`_controller_flight_stats`), *armor_lookup* build_armor_lookup's
    (:func:`_armor_stats` values)."""
    vpc = _find(root, "VehicleComponentParams")
    if vpc is None:
        return ""

    crew_size = vpc.get("crewSize")
    career_key = (vpc.get("vehicleCareer") or "").lstrip("@")
    role_key   = (vpc.get("vehicleRole")   or "").lstrip("@")
    career = (loc or {}).get(career_key) if career_key else None
    role   = (loc or {}).get(role_key)   if role_key   else None

    bbox   = vpc.find("maxBoundingBoxSize")
    length = bbox.get("y") if bbox is not None else None

    # Insurance — DataForge tag is lowercase 'shipInsuranceParams', __type is 'ShipInsuranceParams'
    ins         = _find(root, "shipInsuranceParams")
    ins_base    = ins.get("baseWaitTimeMinutes")      if ins is not None else None
    ins_express = ins.get("mandatoryWaitTimeMinutes") if ins is not None else None

    # Default loadout summary
    weapons_line, core_line = _loadout_summary(root)

    # Default armor (via hardpoint_armor/hardpoint_armour loadout entry → armor
    # XML lookup). Both spellings appear in the data — American form is more
    # common (~554 ships) but some use British (~262).
    armor_block = ""
    if armor_lookup:
        for entry in root.iter("SItemPortLoadoutEntryParams"):
            if entry.get("itemPortName") in ("hardpoint_armor", "hardpoint_armour"):
                armor_class = (entry.get("entityClassName") or "").lower()
                if armor_class:
                    armor_stats = armor_lookup.get(armor_class)
                    if armor_stats is not None:
                        armor_block = _armor_stats_block(armor_stats)
                break

    # Flight stats from controller
    scm = max_spd = boost_fwd = boost_bwd = None
    pitch = roll = yaw = None
    if controller_stats is not None:
        scm, max_spd, boost_fwd, boost_bwd, pitch, roll, yaw = controller_stats

    lines = []

    if scm is not None or max_spd is not None:
        lines.append(f"{_t('SCM')}: {_fmt(scm, ' m/s')}  |  {_t('Max')}: {_fmt(max_spd, ' m/s')}")
    if boost_fwd is not None or boost_bwd is not None:
        lines.append(f"{_t('Boost')}: +{_fmt(boost_fwd, ' m/s')}  /  -{_fmt(boost_bwd, ' m/s')}")
    if pitch is not None:
        lines.append(
            f"{_t('Pitch')}: {_fmt(pitch, '°/s')}  |  {_t('Roll')}: {_fmt(roll, '°/s')}  |  {_t('Yaw')}: {_fmt(yaw, '°/s')}"
        )

    basics = []
    if crew_size is not None: basics.append(f"{_t('Crew')}: {_fmt(crew_size)}")
    if length    is not None: basics.append(f"{_t('Length')}: {_fmt(length, 'm', 1)}")
    if career    is not None: basics.append(f"{_t('Class')}: {career}")
    if role      is not None: basics.append(f"{_t('Role')}: {role}")
    if basics:
        lines.append("  |  ".join(basics))

    if weapons_line:
        lines.append(weapons_line)
    if core_line:
        lines.append(core_line)
    if armor_block:
        lines.append(armor_block)

    if ins_base is not None:
        lines.append(
            f"{_t('Insurance')}: {_fmt(ins_base, ' min', 2)} {_t('base')}  |  {_fmt(ins_express, ' min', 2)} {_t('express')}"
        )

    return "\\n".join(lines)


def scan_spaceships(
    spaceships_dir: Path,
    controller_lookup: dict,
    loc: dict,
    armor_lookup: dict | None = None,
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
    prepend: bool = False,
) -> dict[str, str]:
    """Scan DataForge spaceship entities and generate ship stat descriptions."""
    out: dict[str, str] = {}
    matched = missed = skipped = discovered = 0

    if xml_path_index is not None and records_dir is not None:
        key = spaceships_dir.relative_to(records_dir).as_posix()
        xml_file_list = sorted(Path(p) for p in xml_path_index.get(key, []))
    else:
        xml_file_list = sorted(spaceships_dir.glob("*.xml"))
    for xml_file in open_ahead(xml_file_list):
        # Skip AI variants, templates, and unmanned variants
        stem = xml_file.stem.lower()
        if "_pu_ai_" in stem or "_ai_template" in stem or "_unmanned_" in stem:
            skipped += 1
            continue

        try:
            root = _parse_xml_file(xml_file)
        except ET.ParseError:
            continue

        # Loc key from VehicleComponentParams.vehicleDescription
        vpc = _find(root, "VehicleComponentParams")
        if vpc is None:
            skipped += 1
            continue
        desc_attr = vpc.get("vehicleDescription", "")
        if not desc_attr.startswith("@") or _is_sentinel_loc_ref(desc_attr):
            skipped += 1
            continue
        loc_key = desc_attr.lstrip("@")

        base_value = loc.get(loc_key)
        # #561: a key base.ini has but leaves blank is not this ship's own
        # description. The game shows such keys elsewhere (the Carrack's
        # interior map labels), so stats written there show up on the map.
        if base_value is not None and not base_value.strip():
            skipped += 1
            continue
        is_discovered = base_value is None
        if is_discovered:
            base_value = _synthesize_description(root, xml_file, loc_key)
            discovered += 1

        # Match ship class to flight controller
        root_tag = root.tag
        ship_class = root_tag.split(".", 1)[1].lower() if "." in root_tag else stem
        controller_stats = controller_lookup.get(ship_class)

        try:
            block = enhancements_ship_dataforge(root, controller_stats, loc, armor_lookup)
        except Exception as e:
            logger.warning(f"Ship enhancements failed for {xml_file.name}: {e}")
            continue

        if block:
            # Deduplicate: first match for a given key wins
            if loc_key not in out:
                out[loc_key] = append_enhancements(base_value, block, prepend=prepend)
                matched += 1
        elif is_discovered:
            if loc_key not in out:
                out[loc_key] = base_value
            matched += 1
        else:
            missed += 1

    logger.info(f"Spaceships: {matched} matched, {discovered} discovered, {missed} no enhancements/key, {skipped} skipped (AI/templates)")
    return out


# ── Ammo lookup builder ───────────────────────────────────────────────────────

def build_ammo_lookup(
    ammo_dir: Path,
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
) -> dict[str, ET.Element]:
    """Parse all ammo XML files and index them by their __ref GUID.

    Falls back to root tag name if __ref is not available.
    """
    lookup: dict[str, ET.Element] = {}
    if not ammo_dir.exists():
        return lookup
    xml_files = (
        _index_rglob(xml_path_index, ammo_dir, records_dir)
        if xml_path_index is not None and records_dir is not None
        else ammo_dir.rglob("*.xml")
    )
    for xml_file in open_ahead(xml_files):
        try:
            root = _parse_xml_file(xml_file)
            # Primary: use __ref attribute (GUID)
            ref = root.get("__ref")
            if ref:
                lookup[ref] = root
            # Fallback: index by file stem if no __ref (helps with FPS ammo)
            else:
                lookup[xml_file.stem] = root
        except ET.ParseError:
            pass
    return lookup


# scitem entity subdir → component-type label (matches the keys in
# tag_builder.DEFAULT_COMPONENT_TYPE_MAPPING). Shared by the standalone
# component generator (_run_gen_components) and the entity_name_tags builder
# (build_scitem_lookups) so the type element renders identically on standalone
# component names AND on the component entries inside mission blueprint lists
# (issue #101 — the lookup builder previously omitted it).
_SUBDIR_TO_TYPE: dict[str, str] = {
    "shieldgenerator": "Shield Generator",
    "cooler":          "Cooler",
    "powerplant":      "Power Plant",
    "quantumdrive":    "Quantum Drive",
    "radar":           "Radar",
}

# #160: a typeless component tag — "[S1-A]" (size, optional grade) with no
# leading CLASS/TYPE token. _component_name_tag emits this as a fallback for
# items that carry Size/Grade but no ship-component class (armour, magazines,
# salvage/mining heads). Such tags are meaningless in blueprint lists, so they
# are filtered out before being woven in. Class/type tags ("[Mil-S1-A]",
# "[SAL-S2]") start with a letter token and don't match.
_TYPELESS_COMPONENT_TAG_RE = re.compile(r"^\[S\d")


def build_scitem_lookups(
    scitem_dir: Path,
    loc: dict[str, str] | None = None,
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
    tag_config: "TagConfig | None" = None,
    forge_dir: Path | None = None,
    patched: "frozenset[str] | None" = None,
) -> tuple[dict[str, tuple[str, str]], dict[str, str], dict[str, str], dict[str, str]]:
    """Single-pass scan of scitem XMLs that produces four lookups:

    * mag_lookup: magazine entity class name → (ammoParamsRecord, maxAmmoCount)
      — derived from SAmmoContainerComponentParams elements.
    * entity_names: __ref UUID → display name (resolved via loc)
      — first @-prefixed Name attribute on any element.
    * entity_names_by_filename: XML filename stem → display name
      — same name as above but indexed by the XML filename instead of
      __ref UUID. Used as a second-tier fallback by
      build_blueprint_pool_lookup when the blueprint references an
      entityClass UUID that doesn't __ref any entity record (CIG WIP
      pattern in PTU patches — blueprints land before the entity UUID
      assignments are finalised). The blueprint's own filename minus
      its `bp_craft_` / `bp_rewards_` prefix matches the entity XML's
      filename in CIG's authored layout.
    * entity_name_tags: __ref UUID → ``[CLASS-Sx-grade]`` tag (e.g.
      ``[MIL-S1-A]``) when the entity is a ship component whose
      description carries the Size:/Grade:/Class: header trio, plus
      two narrower exceptions (#266 follow-up): a Type-only tag for
      size-less Fuel Nozzle entities (matching
      enhancements_bare_type_tags), and a Type+Size tag for ship-mounted
      Mining Laser entities (matching _ship_weapon_name_tag_factory's own
      mining-laser branch) despite living under the excluded "weapons"
      subtree. Everything else under "weapons" (combat weapons, FPS
      gear, missiles, ammo) still gets no entry. Used by blueprint pool
      resolution to apply the same annotation to blueprint reward names
      that the components/ship-weapon pipelines apply to stock item
      titles, so a mission's "POTENTIAL BLUEPRINTS" list reads e.g.
      "Norfield [MIL-S1-A]" or "Norfield [Fuel Nozzle]" instead of bare
      "Norfield" -- without this, the tag only ever appeared on the
      item's own name, never inside the mission text a player actually
      reads.

    Walking the scitem tree once instead of twice (magazines + entity names
    used to iterate independently) cuts ~30s off the run since there are
    ~24k files under entities/scitem/.

    The walk itself (:func:`_scitem_facts`) reads only XML facts, so with
    *forge_dir* it is cached once per DataForge build in the
    ``scitem_lookups`` pickle, and the names and tags are rendered from
    those facts, *loc* and *tag_config* on every run
    (:func:`_render_scitem_lookups`). A Tag Builder change used to key the
    whole pickle and re-parse all ~24k scitem files (#522). *forge_dir* is
    also where the item database is, which holds those facts already
    (:func:`_item_files`, for *patched* too).
    """
    if not scitem_dir.exists():
        return {}, {}, {}, {}

    def _builder() -> tuple:
        return _scitem_facts(scitem_dir, xml_path_index=xml_path_index, records_dir=records_dir,
                             forge_dir=forge_dir, patched=patched)

    facts = (
        _cached_lookup(forge_dir, "scitem_lookups", _builder)
        if forge_dir is not None
        else _builder()
    )
    return _render_scitem_lookups(facts, loc or {}, tag_config)


# The magazine component build_scitem_lookups looks for, and the attribute
# whose absence from a file's bytes lets _scitem_facts find it with lxml's
# own tag filter (see there).
_MAGAZINE_TYPE = "SAmmoContainerComponentParams"
_POLY_TYPE_ATTR_BYTES = b"__polymorphicType"


def _holds_no_poly_type_attr(data: bytes) -> bool:
    """True when the XML document *data* certainly has no
    ``__polymorphicType`` attribute: its bytes never spell the name, and the
    document starts with an ASCII ``<`` (after an optional UTF-8 byte-order
    mark and blanks) with no NUL byte next to it, so it is in an
    ASCII-compatible encoding (UTF-8, as unforge writes) where an attribute
    name always appears as its ASCII bytes. UTF-16, UTF-32 and EBCDIC
    documents answer False and take the full loop."""
    head = data[3:] if data.startswith(b"\xef\xbb\xbf") else data
    head = head[:64].lstrip(b" \t\r\n")
    return head[:1] == b"<" and b"\x00" not in head[:4] and _POLY_TYPE_ATTR_BYTES not in data


def _scitem_facts(
    scitem_dir: Path,
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
    forge_dir: Path | None = None,
    patched: "frozenset[str] | None" = None,
) -> tuple:
    """The XML half of :func:`build_scitem_lookups`, with no loc or Tag
    Builder input, so it can be cached per DataForge build (#522).

    The XML comes from :func:`_item_files`, which mostly has only the values
    read here: a new one has to be added to ``dcb_items.read_items`` too.

    Returns ``(mag_lookup, names, tag_candidates)``, all builtins so the
    pickle loads under any module name:

    * mag_lookup: magazine entity class name -> (ammoParamsRecord,
      maxAmmoCount), from the first SAmmoContainerComponentParams element.
    * names: ``(ref, filename stem lowercased, name loc key)`` for each
      entity with an ``@``-prefixed Name attribute (the first one), in file
      order.
    * tag_candidates: ``(ref, desc loc key, component type, component tag
      facts, mining laser name)`` for each entity with a __ref and a
      non-sentinel description key that may carry a blueprint-list tag, in
      file order. A mining laser (under ``weapons``, with
      SEntityComponentMiningLaserParams) has component tag facts None and
      its entity class name; anything else under ``weapons`` is left out;
      every other entity has its :func:`_component_tag_facts` and a mining
      laser name of None.
    """
    mag_lookup: dict[str, tuple[str, str]] = {}
    names: list[tuple[str, str, str]] = []
    tag_candidates: list[tuple] = []
    null_uuid = "00000000-0000-0000-0000-000000000000"
    for xml_file, data in _item_files(scitem_dir, xml_path_index, records_dir, forge_dir, patched):
        try:
            root = ET.fromstring(data)
        except ET.ParseError:
            continue

        ref = root.get("__ref", "")
        entity_name = root.tag.split(".")[-1] if "." in root.tag else xml_file.stem
        found_mag = False
        name_loc_key: str | None = None
        desc_loc_key: str | None = None

        # Most files hold no __polymorphicType at all, and then every
        # element's _poly_type is its tag, so the first magazine element is
        # simply the first element with that tag: lxml finds it in C instead
        # of _poly_type running on every element (about 10M calls on a full
        # cache). Files that do hold the attribute keep the loop below.
        if _holds_no_poly_type_attr(data):
            mag = next(root.iter(_MAGAZINE_TYPE), None)
            if mag is not None:
                ammo_ref = mag.get("ammoParamsRecord", "")
                max_ammo = mag.get("maxAmmoCount", "")
                if ammo_ref and ammo_ref != null_uuid:
                    mag_lookup[entity_name] = (ammo_ref, max_ammo)
            found_mag = True

        for elem in root.iter():
            if not found_mag and _poly_type(elem) == _MAGAZINE_TYPE:
                ammo_ref = elem.get("ammoParamsRecord", "")
                max_ammo = elem.get("maxAmmoCount", "")
                if ammo_ref and ammo_ref != null_uuid:
                    mag_lookup[entity_name] = (ammo_ref, max_ammo)
                found_mag = True
            if name_loc_key is None:
                name_attr = elem.get("Name", "")
                if name_attr and name_attr.startswith("@"):
                    name_loc_key = name_attr.lstrip("@")
            if desc_loc_key is None:
                desc_attr = elem.get("Description", "")
                if desc_attr and desc_attr.startswith("@") and not _is_sentinel_loc_ref(desc_attr):
                    desc_loc_key = desc_attr.lstrip("@")
            if found_mag and name_loc_key is not None and desc_loc_key is not None:
                break

        # Indexed by filename stem whether or not the entity has a __ref --
        # the filename fallback in BP resolution doesn't care about the
        # UUID, only the display name.
        if name_loc_key is not None:
            names.append((ref, xml_file.stem.lower(), name_loc_key))

        # Blueprint-list tag candidates; the tag itself depends on the
        # English description text and the Tag Builder config, so it is
        # rendered per run in _render_scitem_lookups. Requires both a __ref
        # to key on and a description loc key.
        if ref and desc_loc_key:
            _parts = {p.lower() for p in xml_file.parts}
            # Weapons of any kind must never carry a component-style name tag.
            # _component_name_tag keys off Size:/Grade:/Class: data that ship
            # weapons and FPS weapons also expose in their description, so
            # without this guard they pick up nonsense tags — FPS guns got
            # "[S30-A] Rifle", and ship weapons got a components-flavoured
            # "[B-S2-A]" that doesn't match the "[Physical-S2]" tag their own
            # item_Name entry carries (from _ship_weapon_name_tag_factory),
            # breaking the Blueprints tracker's name matching for every ship
            # weapon (#220). All weapon/missile/rocket-pod entities live under
            # a "weapons" parent dir, distinct from the component subdirs in
            # _SUBDIR_TO_TYPE, so excluding that whole subtree here is safe.
            # Weapons/missiles are meant to pass through bare (per request +
            # the docstring above) since they have their own tag mechanisms
            # (or none) that aren't wired into blueprint-pool weaving.
            #
            # Mining lasers are the one "weapons" exception (#266 follow-up):
            # they're not combat weapons (no damage breakdown, so
            # _component_name_tag would never fire for them anyway) but ARE
            # a real component type with a real Size, tagged via the same
            # Type+Size shape _ship_weapon_name_tag_factory already applies
            # to their own item_Name.
            if "weapons" in _parts:
                if _find(root, "SEntityComponentMiningLaserParams") is not None:
                    tag_candidates.append(
                        (ref, desc_loc_key, "", None, _mining_laser_name_attr(root))
                    )
            else:
                # Derive the component type from the entity's subdir so the
                # blueprint-list tag carries the same Type element the
                # standalone component path emits (#101). Non-component
                # entities won't be under these subdirs (comp_type stays "")
                # and _component_name_tag returns None for them regardless.
                comp_type = next(
                    (t for sd, t in _SUBDIR_TO_TYPE.items() if sd in _parts), ""
                )
                tag_candidates.append(
                    (ref, desc_loc_key, comp_type, _component_tag_facts(root), None)
                )

    return mag_lookup, names, tag_candidates


def _render_scitem_lookups(
    facts: tuple,
    loc: dict[str, str],
    tag_config: "TagConfig | None" = None,
) -> tuple[dict[str, tuple[str, str]], dict[str, str], dict[str, str], dict[str, str]]:
    """Turn :func:`_scitem_facts` into build_scitem_lookups' four lookups:
    names resolved through *loc* (the English base.ini, #30) and the
    blueprint-list tags rendered with *tag_config*, in the walk's file order
    so every dict keeps the insertion order the single walk gave it."""
    mag_lookup, names, tag_candidates = facts
    entity_names: dict[str, str] = {}
    entity_names_by_filename: dict[str, str] = {}
    entity_name_tags: dict[str, str] = {}

    for ref, stem, name_loc_key in names:
        resolved_display_name = loc.get(name_loc_key, name_loc_key)
        if ref:
            entity_names[ref] = resolved_display_name
        if resolved_display_name:
            entity_names_by_filename[stem] = resolved_display_name

    mining_tag_cfg = _build_mining_laser_tag_cfg(tag_config)
    for ref, desc_loc_key, comp_type, comp_facts, mining_name in tag_candidates:
        desc_value = loc.get(desc_loc_key, "")
        if not desc_value:
            continue
        if comp_facts is None:
            tag = _mining_laser_tag_from_name(desc_value, mining_name, mining_tag_cfg)
        else:
            tag = _component_name_tag_from_facts(
                desc_value, comp_facts, config=tag_config, component_type=comp_type
            )
            # #266 follow-up: Fuel Nozzle carries no
            # Size:/Grade:/Class: at all, so _component_name_tag above
            # always returns None for them -- fall back to the same
            # Type-only bare-type tag enhancements_bare_type_tags
            # applies to their own item_Name.
            if not tag:
                tag = _bare_type_tag_from_desc(desc_value, tag_config)
        # #160: armour, magazines, salvage/mining heads and other FPS
        # gear expose Size + Grade in their AttachDef but no ship
        # component CLASS, so _component_name_tag falls back to a
        # typeless "[S1-A]" (size+grade only). That tag is meaningless
        # in a POTENTIAL BLUEPRINTS list — users reported it as an
        # unknown tag. Only weave CLASS/TYPE-qualified tags (e.g.
        # "[Mil-S1-A]", "[SAL-S2]") into blueprint lists; drop the
        # typeless fallback so these items show bare.
        if tag and not _TYPELESS_COMPONENT_TAG_RE.search(tag):
            entity_name_tags[ref] = tag

    return mag_lookup, entity_names, entity_names_by_filename, entity_name_tags


def build_magazine_lookup(scitem_dir: Path) -> dict[str, tuple[str, str]]:
    """Back-compat wrapper around build_scitem_lookups — returns magazines only."""
    mag_lookup, _, _, _ = build_scitem_lookups(scitem_dir)
    return mag_lookup


# ── DataForge directory scanner ───────────────────────────────────────────────

def scan_entity_dir(
    entity_dir: Path,
    enhancement_fn,
    ammo_lookup: dict | None = None,
    loc: dict | None = None,
    loc_key_fn = None,
    generate_name_tags: bool = False,
    name_tag_fn = None,
    name_tag_placement: str = "prepend",
    separator: str = ENHANCEMENT_SEPARATOR,
    capture_all: bool = False,
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
    tag_loc: dict | None = None,
    prepend: bool = False,
) -> dict[str, str]:
    """
    Scan all XML files in entity_dir, extract localization key + enhancements,
    and return {loc_key: augmented_value}. For keys missing from `loc`, a
    synthetic description is built from XML attributes so discovered items
    still appear in the output.

    ammo_lookup is passed to enhancement_fn only when it accepts it (weapons).
    loc is the base.ini localization dict for value lookup.
    loc_key_fn is an optional custom function to extract the localization key (defaults to _loc_key).
    generate_name_tags: if True, also generate item_Name* entries with [CLASS-SIZE-GRADE] tags
        derived from the component description text.
    capture_all: if True, emit entries even when enhancement_fn returns empty (for missions).
    tag_loc: optional loc dict the name taggers parse instead of `loc` —
        the English base.ini when generating against a translated one (#30),
        since the structured "Size:/Grade:/Class:" fields the taggers read
        only exist in the English text. Falls back to `loc` per-key.
    """
    if loc_key_fn is None:
        loc_key_fn = _loc_key

    out: dict[str, str] = {}
    matched = missed = skipped = discovered = 0

    xml_files = (
        _index_rglob(xml_path_index, entity_dir, records_dir)
        if xml_path_index is not None and records_dir is not None
        else entity_dir.rglob("*.xml")
    )
    for xml_file in open_ahead(xml_files):
        try:
            root = _parse_xml_file(xml_file)
        except ET.ParseError:
            continue

        key = loc_key_fn(root)
        if not key:
            skipped += 1
            continue

        base_value = (loc or {}).get(key)
        is_discovered = base_value is None
        if is_discovered:
            base_value = _synthesize_description(root, xml_file, key)
            discovered += 1

        try:
            if ammo_lookup is not None:
                enhancements_block = enhancement_fn(root, ammo_lookup)
            else:
                enhancements_block = enhancement_fn(root)
        except Exception as e:
            logger.warning(f"Enhancements failed for {xml_file.name}: {e}")
            continue

        if enhancements_block:
            out[key] = append_enhancements(base_value, enhancements_block, separator,
                                           prepend=prepend)
            matched += 1
        elif capture_all or is_discovered:
            # Still emit the base value so all missions / discovered items are captured
            if key not in out:
                out[key] = base_value
            matched += 1
        else:
            missed += 1

        # Generate item_Name* tag from description metadata (e.g., [MIL-S1-A]
        # or [S1-CS] for missiles). Also tag the matching *_short loc key
        # when base.ini carries one — the short name is what shows in
        # compact UI lanes (turret slots, loadout summaries, hangar cargo),
        # so the annotation is arguably more valuable there than on the
        # full name.
        if generate_name_tags and loc:
            name_key = _loc_name_key(root)
            if name_key:
                name_value = loc.get(name_key)
                is_discovered_name = name_value is None
                if is_discovered_name:
                    # Synthesize name from XML file stem
                    name_value = _humanize_key(xml_file.stem)
                if name_value:
                    tagger = name_tag_fn or _component_name_tag
                    # Tags parse English structured fields; prefer the
                    # English desc when a tag_loc is supplied (#30).
                    tag_source = (tag_loc or {}).get(key) or base_value
                    tag = tagger(tag_source, root)
                    if tag:
                        # `placement` is the user-configurable choice on the
                        # Tag Builder; default "prepend" puts the tag in
                        # front of the name so it sorts/scans naturally
                        # next to its neighbors. join_tag sniffs the tag
                        # string itself for its enclosing style (#352) rather
                        # than trusting a single passed-in config: `tagger`
                        # can be `_ship_weapon_name_tag_factory`'s closure,
                        # which dispatches between TWO different TagConfigs
                        # (damage-based vs. mining-laser-style) per item, so
                        # there's no single "the" enclosing available here.
                        out[name_key] = join_tag(name_value, tag, name_tag_placement)
                        short_key = f"{name_key}_short"
                        short_value = loc.get(short_key)
                        if short_value:
                            out[short_key] = join_tag(short_value, tag, name_tag_placement)

    logger.info(f"{entity_dir.name}: {matched} matched, {discovered} discovered, {missed} no enhancements, {skipped} no loc key")
    return out


# ── Process-pool entry points ─────────────────────────────────────────────────
# Module-level (not closures) so they can be called cleanly from the thread pool
# and reasoned about in isolation without capturing main()'s local scope.
# Each receives the shared context dict built in main() and returns its output.
# Progress ticks are intentionally omitted here — the main process ticks once
# per future as it completes, keeping all Qt signal emission off subprocesses.

def _mirror_scitem_siblings(out: dict[str, str], loc: dict[str, str]) -> tuple[int, int]:
    """Mirror component enhancements onto the loc-key spellings the game may render.

    CIG ships some components under several loc-key spellings for one item: an
    ``item_DescX_SCItem`` plus a bare ``item_DescX``, and lower/capitalized and
    underscore/no-underscore forms. The generator only enhances the key the
    entity XML references, so a sibling spelling the game actually displays would
    show stock text with no stats / [CLASS-Sx-grade] tag. This propagates the
    enhanced value onto those siblings in ``out``, in place, and returns
    ``(scitem_sibling_count, legacy_sibling_count)`` for logging.
    """
    comp_types = ("COOL", "SHLD", "POWR", "QDRV", "RADR")
    sibling_count = 0
    for key, value in list(out.items()):
        if not key.endswith("_SCItem"):
            continue
        base_key = key[:-len("_SCItem")]

        # Mirror to the bare-key variant(s) — both the as-is strip and the
        # CAPITALIZED form. CIG ships some components with BOTH an
        # ``item_DescX_SCItem`` and a same-case bare ``item_DescX`` holding the
        # stock description — e.g. the S3 Juno Starwerk and ARCCorp QDRVs on
        # PTU 4.8 (Agni / Vesta / Fissure / Impulse). Others reference a
        # LOWERCASE ``item_name*`` / ``item_desc*`` _SCItem key from the entity
        # XML while the game RENDERS the capitalized bare key (``item_Name*`` /
        # ``item_Desc*``) — every S3 QDRV does this: Balandin, Erebos, Wanderer,
        # Drifter, Ranger, Metis, Tyche, TS2 (#190). The game can render either
        # key, and without this mirror the displayed bare key shows stock text
        # with no annotations / stats / [CLASS-Sx-grade] tag. Done BEFORE the
        # comp_types underscore-variant check below so all legacy siblings
        # propagate.
        bare_targets = [base_key]
        if base_key.startswith("item_name"):
            bare_targets.append("item_Name" + base_key[len("item_name"):])
        elif base_key.startswith("item_desc"):
            bare_targets.append("item_Desc" + base_key[len("item_desc"):])
        for target in bare_targets:
            if target not in loc or target in out:
                continue
            if target.startswith("item_Desc"):
                base_value = loc[target]
                if ENHANCEMENT_SEPARATOR in value:
                    out[target] = base_value + value[value.index(ENHANCEMENT_SEPARATOR):]
                else:
                    out[target] = value
            elif target.startswith("item_Name"):
                tag_match = re.search(r"\s(\[[A-Z0-9\-]+\])\s*$", value)
                if tag_match:
                    out[target] = f"{loc[target]} {tag_match.group(1)}"
                else:
                    out[target] = value
            else:
                out[target] = value
            sibling_count += 1

        for ct in comp_types:
            desc_prefix = f"item_Desc{ct}_"
            if base_key.startswith(desc_prefix):
                sibling = f"item_Desc_{ct}_{base_key[len(desc_prefix):]}"
                if sibling not in out and sibling in loc:
                    sibling_base = loc[sibling]
                    if ENHANCEMENT_SEPARATOR in value:
                        out[sibling] = sibling_base + value[value.index(ENHANCEMENT_SEPARATOR):]
                    else:
                        out[sibling] = value
                    sibling_count += 1
                break
            name_prefix = f"item_name{ct}_"
            if base_key.startswith(name_prefix):
                sibling = f"item_Name_{ct}_{base_key[len(name_prefix):]}"
                if sibling not in out and sibling in loc:
                    out[sibling] = value
                    sibling_count += 1
                break

    inv_sibling_count = 0
    for key, value in list(out.items()):
        for prefix_with, prefix_without in (
            ("item_Desc_", "item_Desc"),
            ("item_Name_", "item_Name"),
        ):
            if not key.startswith(prefix_with):
                continue
            rest = key[len(prefix_with):]
            if not rest or "_" not in rest:
                continue
            head = rest.split("_", 1)[0]
            if head not in comp_types:
                continue
            legacy_sibling = prefix_without + rest
            if legacy_sibling in out or legacy_sibling not in loc:
                continue
            if prefix_with == "item_Desc_":
                legacy_base = loc[legacy_sibling]
                if ENHANCEMENT_SEPARATOR in value:
                    out[legacy_sibling] = legacy_base + value[value.index(ENHANCEMENT_SEPARATOR):]
                else:
                    out[legacy_sibling] = value
            else:
                tag_match = re.search(r"\s(\[[A-Z0-9\-]+\])\s*$", value)
                if tag_match:
                    out[legacy_sibling] = f"{loc[legacy_sibling]} {tag_match.group(1)}"
                else:
                    out[legacy_sibling] = value
            inv_sibling_count += 1
            break

    return sibling_count, inv_sibling_count


# ── Medical consumables (CureLife pens) ──────────────────────────────────────
# The only enhancement category with no DataForge dependency: the stock
# item_Desc for every pen is pure lore ("From the Empire's most trusted
# medical company...") and never states what the item actually does in
# gameplay terms. There's no XML stat to extract — this is fixed, curated
# copy keyed directly off the loc keys already present in base.ini.
MEDICAL_CONSUMABLE_EFFECTS: dict[str, str] = {
    "item_Desccrlf_consumable_adrenaline_01":     "Reduces concussion symptoms, normalizes weapon handling and movement speed.",
    "item_Desccrlf_consumable_steroids_01":       "Reduces vision and hearing symptoms, normalizes stamina.",
    "item_Desccrlf_consumable_radiation_01":      "Reduces injuries from radiation.",
    "item_Desccrlf_consumable_overdoseRevival_01": "Revives an overdosed person (if not incapacitated), doubles decay rate of Blood Drug Level.",
    "item_Desccrlf_consumable_healing_01":        "Restores health and stops bleeding. When used on another person recovers from incapacitated state.",
    "item_Desccrlf_consumable_painkiller_01":     "Reduces pain symptoms, normalizes movement ability.",
    "item_Desccrlf_consumable_oxygen_01":         "Recharges Oxygen reserves of a suit.",
}


def enhancements_medical_consumables(ctx: dict) -> dict[str, str]:
    """Append a plain-text effect summary to each known CureLife pen.

    No entity XML scan (see MEDICAL_CONSUMABLE_EFFECTS above) — just looks
    each key up directly in the parsed base.ini and appends via the same
    append_enhancements() every other category uses, so it respects the
    user's stats-prepend preference and plays nicely with re-runs. Plain
    text, no <EM4> — the in-game inventory tooltip doesn't render it any
    better than the Vehicle Loadout Manager did (see the mining-laser/
    salvage-tool EM4 fix). Uses the "--- EFFECT ---" header (not the shared
    "--- STATS ---" one) since there's no numeric stat here, just the effect
    line itself — no redundant "Effect:" prefix needed under that header.

    It reads only base.ini and no DataForge XML, so it needs no
    DATAFORGE_KEEP_SUBPATHS entry (see scripts/CLAUDE.md → Medical
    consumables). If CIG rewords a pen's lore, the old copy stays in
    medical_consumables_enhancements.ini until the next Generate. Low
    stakes, since pen lore rarely changes.
    """
    loc = ctx["loc"]
    prepend = ctx.get("stats_prepend", False)
    out: dict[str, str] = {}
    for key, effect in MEDICAL_CONSUMABLE_EFFECTS.items():
        if key not in loc:
            continue
        out[key] = append_enhancements(loc[key], _t(effect), separator=EFFECT_SEPARATOR, prepend=prepend)
    logger.info(f"Finished medical consumables ({len(out)} entries)")
    return out


# ── Bare-type tags for size-less components (#266) ──────────────────────────
# Some component-adjacent items (fuel nozzles so far; more may follow) carry
# no Size:/Grade:/Class: of their own -- there's nothing to hang the usual
# [MIL-S1-A] shape off of, so a Type-only tag is their only option. Gated
# by the same "Type" element toggle as every other DEFAULT_COMPONENT_TYPE_
# MAPPING entry (Shield Generator, Cooler, ...) -- users opt in via the
# Tag Builder's Components > Type checkbox like any other component, they
# don't get force-shown just because they'd otherwise have no other tag.
#
# Identified by the description's own "Item Type: X" line, NOT by loc-key
# naming -- fuel nozzles alone ship under at least two different key
# conventions for different manufacturers (item_fuelnozzle_MISC_Standard_*
# for MISC/RN-7s, but Nozzle_FuelGiver_GRIN_NozzleSecure_* for Greycat's
# Marlin/Lindstrom and Nozzle_FuelGiver_SHIN_*  for Shubin's Bendix/Torrez/
# Ezra -- confirmed via the String Editor and tests/fixtures/kraken_global_
# latest.ini). Matching the stock "Item Type:" text is the only approach
# that generalises across manufacturer-specific key names. Deliberately a
# small explicit allow-list rather than "any DEFAULT_COMPONENT_TYPE_MAPPING
# name" -- items like Shield Generator already get tagged via the strict
# Class-based DataForge scan path (_component_name_tag), and blindly
# matching their Item Type text here too would double-tag them.
_BARE_TYPE_NAMES: frozenset[str] = frozenset({"Fuel Nozzle"})


def _component_element(cfg: "TagConfig", kind: str) -> "ElementSpec | None":
    """Look up one element kind (its enabled flag + style) on a TagConfig."""
    for el in cfg.elements:
        if el.kind == kind:
            return el
    return None


def _bare_type_tag_from_desc(desc_value: str, comp_cfg: "TagConfig | None") -> str | None:
    """Render a Type-only tag (e.g. ``[Fuel Nozzle]``) for a size-less
    item (Fuel Nozzle) from its raw description text, or
    None when the description's Item Type isn't in the small bare-type
    allow-list (_BARE_TYPE_NAMES) or the user hasn't enabled the
    Components > Type element.

    Shared by enhancements_bare_type_tags (per base.ini Name/Desc pair,
    tags the item's own name) and build_scitem_lookups (per scanned
    entity XML, tags its mission-blueprint bullet) so the two Type-only
    tagging paths can't drift out of sync (#266 follow-up).
    """
    if comp_cfg is None or ElementSpec is None or render_tag is None:
        return None
    type_el = _component_element(comp_cfg, "type")
    if type_el is None or not type_el.enabled:
        return None
    type_m = _ITEM_TYPE_LINE_RE.search(desc_value)
    type_name = type_m.group(1).strip() if type_m else None
    if type_name not in _BARE_TYPE_NAMES:
        return None
    tag_cfg = TagConfig(
        elements=[ElementSpec(kind="type", enabled=True, style=type_el.style or "med")],
        separator=comp_cfg.separator,
        enclosing=comp_cfg.enclosing,
        placement=comp_cfg.placement,
        class_mapping=comp_cfg.class_mapping,
    )
    return render_tag(tag_cfg, {"type": type_name})


def enhancements_bare_type_tags(ctx: dict) -> dict[str, str]:
    """Tag size-less component items with a Type-only bracket tag (#266).

    Only fires when the user has the Components > Type element enabled --
    same opt-in switch that gates Shield Generator/Cooler/Power Plant/etc.
    Type tags. Respects whatever abbreviation length (short/medium/long)
    they've chosen for it. The name comes from the run's own loc, but the
    "Item Type:" line is read from the English loc (tag_loc) first: a
    translated description has no English "Item Type: Fuel Nozzle" line, so
    a translated run used to leave the nozzle names bare while their mission
    bullets (bare_type_name_tag_lookup, also English) were tagged.
    """
    loc = ctx["loc"]
    tag_loc = ctx.get("tag_loc") or loc
    tag_configs = ctx.get("tag_configs") or {}
    comp_cfg = tag_configs.get("components") or DEFAULT_TAG_CONFIGS.get("components")
    if comp_cfg is None:
        return {}
    placement = getattr(comp_cfg, "placement", "prepend")

    out: dict[str, str] = {}
    for key, name_value in loc.items():
        if not name_value:
            continue
        kl = key.lower()
        if not kl.endswith("_name"):
            continue
        desc_key = f"{key[:-len('_Name')]}_Desc"
        desc_value = tag_loc.get(desc_key) or loc.get(desc_key, "")
        if not desc_value:
            continue
        tag = _bare_type_tag_from_desc(desc_value, comp_cfg)
        if not tag:
            continue
        out[key] = join_tag(name_value, tag, placement)
        short_key = f"{key}_short"
        short_value = loc.get(short_key)
        if short_value:
            out[short_key] = join_tag(short_value, tag, placement)

    logger.info(f"Finished bare-type tags ({len(out)} entries)")
    return out


def bare_type_name_tag_lookup(loc: dict, comp_cfg: "TagConfig | None") -> dict[str, str]:
    """Map each bare-type item's DISPLAY NAME to its Type-only tag,
    derived purely from base.ini Name/Desc pairs — no entity XML involved.

    Fuel nozzles' entity XMLs aren't UUID-linked to their crafting
    blueprints in CIG's data (the root cause behind #281's garbled names),
    so build_blueprint_pool_lookup's entity_name_tags — keyed by entity
    __ref — can never supply their tag no matter which resolution tier
    the *name* came from. The loc pairs, however, carry everything needed:
    the item's real name and a description whose "Item Type:" line is
    exactly what _bare_type_tag_from_desc keys on. This is the same
    loc-only derivation that already tags these items in the components
    strings (enhancements_bare_type_tags — the reason the tag shows
    correctly in the String Editor), reshaped as name → tag so the
    blueprint-pool weave can fall back to it when the entity-XML route
    has nothing (#266 follow-up / live 2.3.0 report).
    """
    out: dict[str, str] = {}
    if not comp_cfg:
        return out
    for key, name_value in loc.items():
        if not name_value:
            continue
        if not key.lower().endswith("_name"):
            continue
        desc_value = loc.get(f"{key[:-len('_Name')]}_Desc", "")
        if not desc_value:
            continue
        tag = _bare_type_tag_from_desc(desc_value, comp_cfg)
        if tag:
            out[name_value] = tag
    return out


def _run_gen_components(ctx: dict) -> dict[str, str]:
    loc             = ctx["loc"]
    ships_scitem    = ctx["ships_scitem"]
    xml_path_index  = ctx.get("xml_path_index")
    records         = ctx["records"]
    tag_configs     = ctx.get("tag_configs") or {}
    comp_cfg        = tag_configs.get("components") or DEFAULT_TAG_CONFIGS.get("components")
    comp_placement  = getattr(comp_cfg, "placement", "prepend") if comp_cfg else "prepend"
    _prepend        = ctx.get("stats_prepend", False)  # #153

    def _make_comp_tagger(comp_type: str):
        def _tagger(desc_value: str, root: ET.Element | None = None) -> str | None:
            return _component_name_tag(desc_value, root, config=comp_cfg, component_type=comp_type)
        return _tagger

    out: dict[str, str] = {}
    for subdir, fn in [
        ("shieldgenerator", enhancements_shield),
        ("cooler",          enhancements_cooler),
        ("powerplant",      enhancements_powerplant),
        ("quantumdrive",    enhancements_quantum_drive),
        ("bombcompartments", enhancements_bomb_rack),
    ]:
        tagger = _make_comp_tagger(_SUBDIR_TO_TYPE.get(subdir, ""))
        out.update(scan_entity_dir(ships_scitem / subdir, fn, loc=loc, generate_name_tags=True,
                                   name_tag_fn=tagger,
                                   name_tag_placement=comp_placement,
                                   xml_path_index=xml_path_index, records_dir=records,
                                   tag_loc=ctx.get("tag_loc"), prepend=_prepend))
    radar_dir = ships_scitem / "radar"
    if radar_dir.exists():
        tagger = _make_comp_tagger(_SUBDIR_TO_TYPE.get("radar", ""))
        out.update(scan_entity_dir(radar_dir, enhancements_radar, loc=loc, generate_name_tags=True,
                                   name_tag_fn=tagger,
                                   name_tag_placement=comp_placement,
                                   xml_path_index=xml_path_index, records_dir=records,
                                   prepend=_prepend,
                                   tag_loc=ctx.get("tag_loc")))

    sibling_count, inv_sibling_count = _mirror_scitem_siblings(out, loc)
    if sibling_count or inv_sibling_count:
        logger.info(
            f"Propagated enhancements to {sibling_count} _SCItem siblings "
            f"and {inv_sibling_count} legacy no-underscore siblings"
        )

    # #266: size-less components (fuel nozzles, ...) -- base.ini-only, no
    # DataForge scan, so run and merge separately from the entity-dir walk
    # above rather than trying to force them through _mirror_scitem_siblings,
    # which targets the SHLD_/POWR_-style variant-naming quirk these items
    # don't share.
    out.update(enhancements_bare_type_tags(ctx))

    return out


def _run_gen_missiles(ctx: dict) -> dict[str, str]:
    loc            = ctx["loc"]
    ships_scitem   = ctx["ships_scitem"]
    xml_path_index = ctx.get("xml_path_index")
    records        = ctx["records"]
    tag_configs    = ctx.get("tag_configs") or {}
    missile_cfg    = tag_configs.get("missiles") or DEFAULT_TAG_CONFIGS.get("missiles")
    missile_placement = getattr(missile_cfg, "placement", "prepend") if missile_cfg else "prepend"
    def _missile_tagger(desc_value: str, root: ET.Element | None = None) -> str | None:
        return _missile_name_tag(desc_value, root, config=missile_cfg)

    out: dict[str, str] = {}
    weapons_dir = ships_scitem / "weapons"
    for missile_dir in [weapons_dir / "missiles", weapons_dir / "rocket_pods"]:
        if missile_dir.exists():
            out.update(scan_entity_dir(
                missile_dir, enhancements_missile,
                loc=loc, generate_name_tags=True, name_tag_fn=_missile_tagger,
                name_tag_placement=missile_placement,
                xml_path_index=xml_path_index, records_dir=records,
                tag_loc=ctx.get("tag_loc"),
                prepend=ctx.get("stats_prepend", False),
            ))
    return out


def _ship_weapon_dispatch(root: ET.Element, vehicle_ammo: dict, loc: dict) -> str:
    """Polymorphic dispatch for entities in ``ships/weapons/``.

    The directory mixes combat weapons (cannons, repeaters, scatterguns)
    with non-combat ship-mounted gear (mining lasers — and likely
    tractor / salvage beams in the future). Pick the right extractor
    based on a marker element present only on the specialised entity:

      - SEntityComponentMiningLaserParams → mining laser → enhancements_mining_laser
      - everything else                  → enhancements_weapon (combat)

    Keeps the single-pass scan_entity_dir wiring intact while letting
    each entity class get the stats most relevant to it.
    """
    if _find(root, "SEntityComponentMiningLaserParams") is not None:
        return enhancements_mining_laser(root)
    return enhancements_weapon(root, vehicle_ammo, loc)


def _fps_weapon_dispatch(root: ET.Element, fps_ammo: dict, loc: dict, mag_lookup: dict) -> str:
    """Polymorphic dispatch for entities in ``weapons/fps_weapons/``.

    Same shape as ``_ship_weapon_dispatch``: handheld salvage tools
    (Renovar XTR + multitool salvage mode) need a different extractor
    than combat FPS weapons, but they live in the same directory.
    """
    if _find(root, "SWeaponActionFireSalvageRepairParams") is not None:
        return enhancements_salvage_tool(root)
    return enhancements_weapon(root, fps_ammo, loc, mag_lookup)


def _run_gen_ship_weapons(ctx: dict) -> dict[str, str]:
    loc            = ctx["loc"]
    ships_scitem   = ctx["ships_scitem"]
    vehicle_ammo   = ctx["vehicle_ammo"]
    xml_path_index = ctx.get("xml_path_index")
    records        = ctx["records"]
    tag_configs    = ctx.get("tag_configs") or {}
    ship_weapon_cfg = tag_configs.get("ship_weapons") or DEFAULT_TAG_CONFIGS.get("ship_weapons")
    ship_weapon_placement = (
        getattr(ship_weapon_cfg, "placement", "prepend") if ship_weapon_cfg else "prepend"
    )
    mining_laser_cfg = tag_configs.get("components") or DEFAULT_TAG_CONFIGS.get("components")
    # Ship weapons gain name tags in 1.3.x (issue #31). The factory captures
    # ammo_lookup so the tagger can resolve the dominant damage type.
    ship_weapon_tagger = _ship_weapon_name_tag_factory(
        vehicle_ammo, config=ship_weapon_cfg, mining_laser_config=mining_laser_cfg,
    )

    out: dict[str, str] = {}
    weapons_dir = ships_scitem / "weapons"
    if weapons_dir.exists():
        out = scan_entity_dir(
            weapons_dir,
            lambda root: _ship_weapon_dispatch(root, vehicle_ammo, loc),
            loc=loc,
            generate_name_tags=True, name_tag_fn=ship_weapon_tagger,
            name_tag_placement=ship_weapon_placement,
            xml_path_index=xml_path_index, records_dir=records,
            tag_loc=ctx.get("tag_loc"),
            prepend=ctx.get("stats_prepend", False),
        )
    logger.info(f"Finished ship weapons ({len(out)} entries)")
    return out


def _run_gen_fps_weapons(ctx: dict) -> dict[str, str]:
    loc            = ctx["loc"]
    records        = ctx["records"]
    fps_ammo       = ctx["fps_ammo"]
    mag_lookup     = ctx["mag_lookup"]
    xml_path_index = ctx.get("xml_path_index")
    out: dict[str, str] = {}
    fps_dir = records / "entities" / "scitem" / "weapons" / "fps_weapons"
    if fps_dir.exists():
        out = scan_entity_dir(
            fps_dir,
            lambda root: _fps_weapon_dispatch(root, fps_ammo, loc, mag_lookup),
            loc=loc,
            xml_path_index=xml_path_index, records_dir=records,
            prepend=ctx.get("stats_prepend", False),
        )
    logger.info(f"Finished FPS weapons ({len(out)} entries)")
    return out


# ── FPS armor weight tags (#492) ─────────────────────────────────────────────
# Every wearable lives under characters/human: armor/ (arms, core, legs,
# backpacks, undersuits), starwear/helmet/ and clothing/.
_WEARABLES_SUBPATH = Path("entities") / "scitem" / "characters" / "human"

# "Item Type:" values that name a weight class outright. CIG uses all three
# nouns: "Heavy Armor", "Light Backpack", "Light Helmet".
_ARMOR_ITEM_TYPE_RE = re.compile(
    r"^(Light|Medium|Heavy|Super Heavy) (?:Armor|Backpack|Helmet)$"
)
# The environment suits (Novikov, Pembroke) say "Heavy Utility" instead.
_UTILITY_ITEM_TYPE_RE = re.compile(r"^(?:Light|Medium|Heavy) Utility$")
# AttachDef SubType → weight class, for armor slots whose description has no
# usable "Item Type:" line. The Arden-CL backpacks spell theirs "LightArmor".
# Anything else ("Helmet" on flight helmets, "Personal" on most backpacks,
# "UNDEFINED" on undersuits) names no weight class.
_ARMOR_SUBTYPE_WEIGHT = {
    "Light": "Light", "LightArmor": "Light",
    "Medium": "Medium",
    "Heavy": "Heavy",
}
# When several entities share one name key, the class later in this order
# wins, so the tag never depends on the order the files were read in. An
# armor class always beats Clothing.
_ARMOR_WEIGHT_PRECEDENCE = ("Clothing", "Light", "Medium", "Heavy", "Utility", "Super Heavy")


def _armor_weight(desc_value: str, attach_type: str, attach_subtype: str) -> str | None:
    """Resolve a wearable to a DEFAULT_ARMOR_WEIGHT_MAPPING key, or None.

    The description's "Item Type:" line wins when it names a class: it is
    the only place that says Super Heavy or Utility (the BUL-H4 and Novikov
    records carry a plain or empty SubType), and it is the text the player
    reads in-game. Otherwise an armor slot's AttachDef SubType decides where
    it names a class (the game's own armor class): most racing and flight
    helmets carry the plain "Helmet" SubType and get None, but the few in a
    Light or Medium slot get that class (the Interceptor racing helmets and
    the OMNI-AFS flight helmets Light, the Giocoso racing helmets Medium).
    Any clothing or accessory slot (eyewear) is Clothing. Undersuits and
    flight suits have no weight class and get None.
    """
    m = _ITEM_TYPE_LINE_RE.search(desc_value or "")
    if m:
        item_type = m.group(1).strip()
        weight_m = _ARMOR_ITEM_TYPE_RE.match(item_type)
        if weight_m:
            return weight_m.group(1)
        if _UTILITY_ITEM_TYPE_RE.match(item_type):
            return "Utility"
    if attach_type.startswith("Char_Armor_"):
        return _ARMOR_SUBTYPE_WEIGHT.get(attach_subtype)
    if attach_type.startswith(("Char_Clothing_", "Char_Accessory_")):
        return "Clothing"
    return None


def build_wearable_index(
    wear_dir: Path,
    xml_path_index: dict | None = None,
    records_dir: Path | None = None,
    forge_dir: Path | None = None,
    patched: "frozenset[str] | None" = None,
) -> list[tuple[str, str, str, str]]:
    """``(name_key, desc_key, attach_type, attach_subtype)`` for every
    wearable entity XML under *wear_dir* that has a real name key.

    Loc-free on purpose so it can be pickle-cached per DataForge build:
    the weight class is resolved later against whichever base.ini is
    loaded. *desc_key* is "" when the entity has no description. The XML
    comes from :func:`_item_files`, as for _scitem_facts.
    """
    out: list[tuple[str, str, str, str]] = []
    for _path, data in _item_files(wear_dir, xml_path_index, records_dir, forge_dir, patched):
        try:
            root = ET.fromstring(data)
        except ET.ParseError:
            continue
        attach = root.find(".//SAttachableComponentParams/AttachDef")
        if attach is None:
            continue
        name_key = _loc_name_key(root)
        if not name_key:
            continue
        out.append((
            name_key,
            _loc_key(root) or "",
            attach.get("Type", ""),
            attach.get("SubType", ""),
        ))
    return out


def _run_gen_armor(ctx: dict) -> dict[str, str]:
    """Tag FPS armor and clothing names with their weight class (#492).

    Writes nothing while the Armor > Weight element is off (the default), so
    the scan is skipped too. Only ``item_Name*`` keys are tagged: a few
    clothing records point their Name at shared item-port strings ("Body")
    that must not change.
    """
    loc     = ctx["loc"]
    tag_loc = ctx.get("tag_loc") or loc
    cfg = _armor_tag_cfg(ctx.get("tag_configs"))
    out: dict[str, str] = {}
    if cfg is None:
        logger.info("Finished armor tags (tag off)")
        return out
    wearables = _ctx_wearables(ctx)
    if wearables is None:
        logger.info("Finished armor tags (no wearables in the DataForge cache)")
        return out

    loc_key_by_lower = {k.lower(): k for k in loc}
    weights = armor_name_weights(wearables, loc, tag_loc, loc_key_by_lower)
    placement = getattr(cfg, "placement", "prepend")
    for name_key, weight in weights.items():
        tag = render_tag(cfg, {"weight": weight})
        if not tag:
            continue
        out[name_key] = join_tag(loc[name_key], tag, placement)
        short_key = loc_key_by_lower.get(f"{name_key}_short".lower())
        if short_key and loc.get(short_key):
            out[short_key] = join_tag(loc[short_key], tag, placement)
    logger.info(f"Finished armor tags ({len(out)} entries)")
    return out


def armor_name_weights(
    wearables: list[tuple[str, str, str, str]],
    loc: dict[str, str],
    tag_loc: dict[str, str] | None = None,
    loc_key_by_lower: dict[str, str] | None = None,
) -> dict[str, str]:
    """``{name_key: weight class}`` for every wearable with a class (#492).

    *wearables* is ``build_wearable_index``'s output. Keys come back in
    base.ini's own spelling: entity XMLs don't always match its casing
    (item_Name_... vs Item_Name_...), and an override has to land on the key
    base.ini carries. The description is looked up the same case-blind way,
    in *tag_loc* (the English base.ini when generating another language)
    first. Only ``item_Name*`` keys with a non-empty name count: a few
    clothing records point their Name at shared item-port strings ("Body").
    Several entities can share one name, so ``_ARMOR_WEIGHT_PRECEDENCE``
    settles which class it gets.
    """
    if tag_loc is None:
        tag_loc = loc
    if loc_key_by_lower is None:
        loc_key_by_lower = {k.lower(): k for k in loc}
    tag_key_by_lower = (
        loc_key_by_lower if tag_loc is loc else {k.lower(): k for k in tag_loc}
    )
    rank = {w: i for i, w in enumerate(_ARMOR_WEIGHT_PRECEDENCE)}
    weights: dict[str, str] = {}
    for name_key, desc_key, attach_type, attach_subtype in wearables:
        if not name_key.lower().startswith("item_name"):
            continue
        real_key = loc_key_by_lower.get(name_key.lower())
        if real_key is None or not loc[real_key]:
            continue
        desc_lower = desc_key.lower()
        tag_desc_key = tag_key_by_lower.get(desc_lower)
        loc_desc_key = loc_key_by_lower.get(desc_lower)
        desc_value = (
            (tag_loc[tag_desc_key] if tag_desc_key else "")
            or (loc[loc_desc_key] if loc_desc_key else "")
        )
        weight = _armor_weight(desc_value, attach_type, attach_subtype)
        if weight is None:
            continue
        current = weights.get(real_key)
        if current is None or rank[weight] > rank[current]:
            weights[real_key] = weight
    return weights


def _armor_tag_cfg(tag_configs) -> "TagConfig | None":
    """The armor TagConfig when its tag is on, else None (#492).

    The Armor tab offers no "None (space only)" enclosing (the Blueprint
    Tracker could not strip a one-word armor tag back off a Game.log name), so
    a hand-edited "none" reads as Square here, as in AppSettings.get_tag_config.
    """
    cfg = (tag_configs or {}).get("armor") or DEFAULT_TAG_CONFIGS.get("armor")
    if render_tag is None or not tag_enabled(cfg):
        return None
    if cfg.enclosing == "none":
        cfg = TagConfig.from_dict({**cfg.to_dict(), "enclosing": "square"})
    return cfg


def _load_wearables(records: Path, forge_dir: Path,
                    xml_path_index: dict | None = None,
                    patched: "frozenset[str] | None" = None) -> "list | None":
    """build_wearable_index's pickle-cached output, or None when the
    DataForge cache has no wearables: no characters/human folder, and no item
    database to hold them."""
    wear_dir = records / _WEARABLES_SUBPATH
    if not wear_dir.exists() and not (forge_dir / DATAFORGE_ITEMS_FILE).exists():
        return None
    return _cached_lookup(
        forge_dir, "wearables",
        lambda: build_wearable_index(wear_dir, xml_path_index, records, forge_dir, patched),
    )


def _ctx_wearables(ctx: dict) -> "list | None":
    """The wearables main() loaded once for this run (ctx["wearables"]), so
    the armor and mission generators never both write wearables.pkl at the
    same time; loaded here instead when a generator is called on its own."""
    wearables = ctx.get("wearables")
    if wearables is not None:
        return wearables
    return _load_wearables(ctx["records"], ctx["forge_dir"], ctx.get("xml_path_index"))


def armor_bullet_names(wearables, en_loc: dict[str, str], cfg) -> dict[str, str]:
    """``{bare English bullet name: that name with its armor tag}`` (#492).

    Uses the same per-name-key class (armor_name_weights), render_tag and
    join_tag as _run_gen_armor, so a POTENTIAL BLUEPRINTS bullet shows the
    tag the item name gets, or none. The bullets follow the annotate toggle,
    not the Gear checkbox (as component tags do), so with Gear off a bullet
    can be tagged while the item name stays bare. Keys are the raw English names (a
    non-breaking space stays) with CIG's size prefix stripped, the strings
    build_scitem_lookups gives the bullets. A display name behind two
    different rendered tags stays bare, so a bullet never shows a tag one of
    its items lacks. *cfg* is _armor_tag_cfg's, so its brackets are never
    "None (space only)".
    """
    if cfg is None:
        return {}
    placement = getattr(cfg, "placement", "prepend")
    tags: dict[str, "str | None"] = {}
    for key, weight in armor_name_weights(wearables, en_loc, en_loc).items():
        tag = render_tag(cfg, {"weight": weight})
        if not tag:
            continue
        bare = _strip_cig_size_prefix(en_loc[key])
        if bare not in tags:
            tags[bare] = tag
        elif tags[bare] != tag:
            tags[bare] = None
    return {bare: join_tag(bare, tag, placement) for bare, tag in tags.items() if tag}


def _run_gen_ships(ctx: dict) -> dict[str, str]:
    records           = ctx["records"]
    loc               = ctx["loc"]
    controller_lookup = ctx["controller_lookup"]
    armor_lookup      = ctx["armor_lookup"]
    xml_path_index    = ctx.get("xml_path_index")
    spaceships_dir = records / "entities" / "spaceships"
    out = scan_spaceships(spaceships_dir, controller_lookup, loc, armor_lookup,
                          xml_path_index=xml_path_index, records_dir=records,
                          prepend=ctx.get("stats_prepend", False))
    logger.info(f"Finished ships ({len(out)} entries)")
    return out


class _PuMissionScan(NamedTuple):
    """What :func:`_scan_pu_missions` reads from the pu_missions XMLs.

    * descs: the description entries, as ``scan_entity_dir`` would write them.
    * spawn_ambiguous_descs: desc keys whose XMLs disagree on hostiles (#165).
    * title_to_descs / cargo_delivery_descs: each title's desc keys, and the
      cargo / delivery haul ones among them (#31, #102).
    * title_xps: each title's positive XP values, in file order.
    * title_xp_refs: ``(title key, record __ref, XP)`` for each of those, so
      the titles can count only the records a released ContractLegacy offers
      (#822, :func:`_offered_broker_entries`).
    * xp_records: ``(title key, XP or None when reading it failed)`` for each
      XML whose title and description are both ``@`` references, for the
      end-of-run "titles skipped" diagnostic.
    """
    descs: dict[str, str]
    spawn_ambiguous_descs: set[str]
    title_to_descs: dict[str, set[str]]
    cargo_delivery_descs: set[str]
    title_xps: dict[str, list[int]]
    xp_records: list[tuple[str, "int | None"]]
    title_xp_refs: "tuple | list" = ()


def _scan_pu_missions(
    pu_missions_dir: Path,
    pu_files: list[Path],
    loc: dict[str, str],
    reputation_lookup: dict[str, int],
    mission_enhancement,
    separator: str,
) -> _PuMissionScan:
    """Read every pu_missions XML once for all of _run_gen_missions' uses
    (#522: they were five separate passes, each parsing every
    file). Each step keeps its own error handling and its file order.

    *mission_enhancement(root, ambiguous_keys)* is enhancements_mission
    with the run's settings. The description entries need every file's
    hostiles first (#165: a desc key whose XMLs disagree on hostiles drops
    its Hostiles line), so each file's enhancement is worked out as it is
    read, plain and, when the file has hostiles, without them, and the
    right one is picked once the pass has seen every file. A file with no
    hostiles reads the same either way.
    """
    desc_host_sigs: dict[str, set] = {}
    entries: list[tuple[str, str, str, "str | None"]] = []
    title_to_descs: dict[str, set[str]] = {}
    cargo_delivery_descs: set[str] = set()
    title_xps: dict[str, list[int]] = {}
    title_xp_refs: list[tuple[str, str, int]] = []
    xp_records: list[tuple[str, "int | None"]] = []
    skipped = discovered = 0
    for xml_file in open_ahead(pu_files):
        try:
            root = _parse_xml_file(xml_file)
        except ET.ParseError:
            continue

        # #165: this file's hostile breakdown, under its desc key.
        hostiles = None
        try:
            hostile_key = _mission_loc_key(root)
            if hostile_key:
                hostiles = _extract_spawn_counts(root).get(SPAWN_HOSTILE, {})
                desc_host_sigs.setdefault(hostile_key, set()).add(tuple(sorted(hostiles.items())))
        except Exception:
            pass

        # The description entry, as scan_entity_dir(loc_key_fn=
        # _mission_loc_key, capture_all=True) makes it.
        key = _mission_loc_key(root)
        if not key:
            skipped += 1
        else:
            base_value = loc.get(key)
            if base_value is None:
                base_value = _synthesize_description(root, xml_file, key)
                discovered += 1
            try:
                plain = mission_enhancement(root, None)
                without_hostiles = (
                    mission_enhancement(root, {key}) if hostiles is None or hostiles else None
                )
            except Exception as e:
                logger.warning(f"Enhancements failed for {xml_file.name}: {e}")
            else:
                entries.append((key, base_value, plain, without_hostiles))

        title_attr = root.get("title", "")
        desc_attr = root.get("description", "")
        if not title_attr.startswith("@") or not desc_attr.startswith("@"):
            continue
        title_key = title_attr.lstrip("@")
        try:
            xp = _extract_mission_xp(root, reputation_lookup)
        except Exception:
            xp = None
        xp_records.append((title_key, xp))
        if _is_sentinel_loc_ref(title_attr) or _is_sentinel_loc_ref(desc_attr):
            continue
        desc_key = desc_attr.lstrip("@")
        title_to_descs.setdefault(title_key, set()).add(desc_key)
        _parts = xml_file.parts
        _i = _parts.index("pu_missions") if "pu_missions" in _parts else -1
        if _i >= 0 and _i + 1 < len(_parts) and _parts[_i + 1] in ("cargo", "delivery"):
            cargo_delivery_descs.add(desc_key)
        if xp is not None and xp > 0:
            title_xps.setdefault(title_key, []).append(xp)
            title_xp_refs.append((title_key, root.get("__ref", ""), xp))

    spawn_ambiguous_descs = {k for k, s in desc_host_sigs.items() if len(s) > 1}
    if spawn_ambiguous_descs:
        logger.info(
            f"#165: suppressing hostiles on {len(spawn_ambiguous_descs)} "
            f"shared-but-inconsistent mission description(s)"
        )

    descs: dict[str, str] = {}
    for key, base_value, plain, without_hostiles in entries:
        block = (
            without_hostiles
            if without_hostiles is not None and key in spawn_ambiguous_descs
            else plain
        )
        if block:
            descs[key] = append_enhancements(base_value, block, separator)
        elif key not in descs:
            descs[key] = base_value
    logger.info(
        f"{pu_missions_dir.name}: {len(entries)} matched, {discovered} discovered, "
        f"0 no enhancements, {skipped} no loc key"
    )
    return _PuMissionScan(descs, spawn_ambiguous_descs, title_to_descs,
                          cargo_delivery_descs, title_xps, xp_records, title_xp_refs)


def _board_reputation_only(
    missions: "dict[str, list[ContractVariant]]",
) -> "tuple[dict[str, list[ContractVariant]], set[str]]":
    """Each title's variants, with an older mission's reputation left out
    where a guild board mission shares its title or description (#822).

    5.0.0 moved missions onto the guild boards and kept the handlers they
    came from, under the same loc keys: the Verified Bounties' title read
    500-16,000 Rep from the old Stanton bounties, and the Bounty Hunters
    Guild certifications' details the old handler's 50. The data tells them
    apart, so no list of names is needed: a board variant's handler says so
    in its availability (``missionBoardAvailability="Career"``), or the
    variant gives its guild reputation (Covalex's Nyx intro shares its texts
    with an older Pyro one and with an old pu_missions record). Only the
    reputation goes: an older variant still counts for its blueprints, its
    ships and the rest (Adagio's older salvage still gives blueprints under
    the board's titles). Also gives the description keys a board variant
    writes, whose text is the board's rather than an old record's."""
    board_titles = {t for t, vs in missions.items() if any(v.board for v in vs)}
    board_descs = {v.desc_key for vs in missions.values() for v in vs if v.board}
    kept: dict[str, list[ContractVariant]] = {}
    for title, variants in missions.items():
        kept[title] = [
            v
            if v.board or (title not in board_titles and v.desc_key not in board_descs)
            else v._replace(success_xp=0, failure_xp=0, guild_xp=0)
            for v in variants
        ]
    return kept, board_descs


def _offered_broker_entries(root) -> set[str]:
    """The pu_missions records (``MissionBrokerEntry`` ``__ref``) that the
    released ContractLegacy entries of one contract generator file offer.

    Most pu_missions records are left from the old mission broker: nothing
    offers them any more, and one whose title a live mission shares gave
    that title its amount (#822: Vaughn's rehire read 250 Rep, the old
    record's, where the live job gives 100). A ContractLegacy or handler
    marked notForRelease offers nothing."""
    refs: set[str] = set()
    for handler in root.iter("ContractGeneratorHandler_Legacy"):
        if handler.get("notForRelease") == "1":
            continue
        for legacy in handler.iter("ContractLegacy"):
            if legacy.get("notForRelease") == "1":
                continue
            entry = legacy.get("missionBrokerEntry")
            if entry:
                refs.add(entry)
    return refs


def _load_ship_spawns(ctx: dict, tags: "dict | None" = None) -> "ShipSpawnIndex | None":
    """The ShipSpawnIndex for this run: the tag tree beside the cache (*tags*,
    read here when not given) and the ship entities' tags (pickled per
    DataForge build), names in the run's language with English behind it.
    None without the tag tree, an older cache's case until it is extracted
    again."""
    forge_dir = ctx["forge_dir"]
    if tags is None:
        tags = load_tag_database(forge_dir / DATAFORGE_TAGS_FILE)
    if not tags:
        logger.info("No tag tree beside the DataForge cache: missions show spawn counts")
        return None
    records = ctx["records"]
    facts = _cached_lookup(forge_dir, "ship_spawn_tags", lambda: build_ship_spawn_facts(
        records / "entities" / "spaceships", ctx.get("xml_path_index"), records))
    index = ShipSpawnIndex(tags, facts, ctx["loc"], ctx.get("tag_loc"),
                           per_type=_ships_per_type(
                               ctx.get("ships_per_type", _SHIPS_PER_TYPE_DEFAULT)))
    return index if index else None


def _load_region_places(ctx: dict, tags: dict) -> dict:
    """The regions' places for this run (_region_places): the location
    templates' facts (pickled per DataForge build) read with the tag tree and
    the run's strings. Empty without the tag tree or the templates, a cache
    extracted before 4.0.0's case, which then has no Regions block."""
    if not tags:
        return {}
    records = ctx["records"]
    facts = _cached_lookup(ctx["forge_dir"], "location_regions",
                           lambda: build_location_region_facts(
                               records / "missiondata" / "pu_locations",
                               ctx.get("xml_path_index"), records))
    return _region_places(facts, tags, ctx["loc"], ctx.get("tag_loc"))


def _run_gen_missions(ctx: dict) -> dict[str, str]:
    """_gen_missions with the ship index and the regions' places set for its run."""
    tags = load_tag_database(ctx["forge_dir"] / DATAFORGE_TAGS_FILE)
    _set_ship_spawns(_load_ship_spawns(ctx, tags))
    _set_region_places(_load_region_places(ctx, tags))
    try:
        return _gen_missions(ctx)
    finally:
        _set_ship_spawns(None)
        _set_region_places({})


def _gen_missions(ctx: dict) -> dict[str, str]:
    records           = ctx["records"]
    forge_dir         = ctx["forge_dir"]
    loc               = ctx["loc"]
    # Whether this run resolves item names in English. main() sets tag_loc to
    # the English loc dict, which IS `loc` on an English run and a separately
    # parsed English base.ini otherwise, so identity here is the language
    # signal without threading a new ctx key. Gates the manual pool-label
    # overrides, which are keyed on English display names and so can never
    # match a translated run -- see _pool_label_override.
    _overrides_ok     = ctx.get("tag_loc") is loc
    if not _overrides_ok:
        logger.info(
            "Blueprint pool label overrides skipped: this run resolves item "
            "names in a non-English language, and the override table is keyed "
            "on English display names. Pools fall back to automatic naming."
        )
    entity_names      = ctx["entity_names"]
    entity_names_by_filename = ctx.get("entity_names_by_filename", {})
    entity_name_tags  = ctx.get("entity_name_tags", {})
    reputation_lookup = ctx["reputation_lookup"]
    standings_lookup  = ctx.get("standings_lookup") or {}
    standing_track_lookup = ctx.get("standing_track_lookup") or {}
    rep_xp_label      = ctx.get("rep_xp_label") or _DEFAULT_REP_XP_LABEL
    mh                = ctx.get("mission_headers") or {}
    mh_em             = ctx.get("mission_header_em") or _DEFAULT_MISSION_HEADER_EM_TAG
    hdr_details       = mh.get("details", _DEFAULT_MISSION_HEADERS["details"])
    hdr_blueprints    = mh.get("blueprints", _DEFAULT_MISSION_HEADERS["blueprints"])
    hdr_items         = mh.get("items", _DEFAULT_MISSION_HEADERS["items"])
    xml_path_index    = ctx.get("xml_path_index")
    # #121: per-field show/hide for the mission DETAILS body. Missing or
    # unknown keys default to True, so an unconfigured run emits the full
    # body exactly as before.
    _mdf = ctx.get("mission_detail_fields") or {}

    def _show(_field: str) -> bool:
        return bool(_mdf.get(_field, True))
    # #331: independent Localization Enhancements toggle for the ore-name
    # "(RS ####)" annotation -- NOT a mission-detail field (it isn't a body
    # line, it patches the ore's own display name loc key), so it isn't
    # gated through _mdf/_show like "resource_signatures" above. Default on,
    # matching the fallback True the boolean fields above use when unset;
    # see _build_mineable_rs_name_overrides for the feature's own history.
    _rs_ore_name_annotations = bool(ctx.get("rs_ore_name_annotations", True))
    # 2.2.0 ("General Tags"): independent show/hide for the [BP]/[ACE]/rep-xp
    # markers appended to the mission TITLE, separate from the body fields
    # above. Missing/unknown keys default to True (prior, unsplit behaviour).
    _mtt = ctx.get("mission_title_tags") or {}

    def _show_title_tag(_field: str) -> bool:
        return bool(_mtt.get(_field, True))
    tag_configs       = ctx.get("tag_configs") or {}
    # User toggle (Enhancements tab) for the inline component and armor
    # (#492) annotation in mission descriptions. Default True preserves
    # v1.4.0 behavior. When False, we pass an empty tag dict so
    # build_blueprint_pool_lookup produces bare names — same code path as
    # the back-compat case locked by
    # test_blueprint_pool_omits_tag_when_dict_unset — and no armor bullets.
    annotate_descs    = ctx.get("annotate_mission_descs", True)
    effective_tags    = entity_name_tags if annotate_descs else {}
    # Mirror the components-pipeline placement onto the BP-pool tag
    # weave so a user who picks "append" sees the same shape in both
    # the components strings AND the POTENTIAL BLUEPRINTS lists inside
    # mission descriptions. Default falls back to the same "prepend"
    # default the rest of the generator uses.
    _comp_cfg         = tag_configs.get("components") or DEFAULT_TAG_CONFIGS.get("components")
    comp_placement    = getattr(_comp_cfg, "placement", "prepend") if _comp_cfg else "prepend"
    # Display-name-keyed Type-only tags for bare-type items (fuel nozzles)
    # whose entity XMLs aren't UUID-linked to their
    # blueprints in CIG's data — entity_name_tags can never cover them, so
    # the blueprint-pool weave falls back to this loc-derived dict. Gated on
    # the same annotate toggle as effective_tags. Read from the English loc:
    # the "Item Type: Fuel Nozzle" line it keys on and the bullet names it is
    # matched against are both English. Reading the run's own language left a
    # translated run's pools untagged, and a later English run reused them
    # from the blueprint_pools pickle, which held the tagged names until it
    # came to hold XML facts only (#522).
    name_fallback_tags = (
        bare_type_name_tag_lookup(ctx.get("tag_loc") or loc, _comp_cfg)
        if annotate_descs else {}
    )
    # Armor weight tags (#492) on POTENTIAL BLUEPRINTS bullets, behind the
    # same toggle. Applied when the bullets are written (see
    # _build_blueprint_body_parts), never baked into the blueprint_pools
    # pickle, so its key needs no armor segment. English loc on purpose: the
    # bullet names come from entity_names, which build_scitem_lookups builds
    # from the English base.ini.
    armor_bullets: dict[str, str] = {}
    _armor_cfg = _armor_tag_cfg(tag_configs) if annotate_descs else None
    if _armor_cfg is not None:
        _wearables = _ctx_wearables(ctx)
        if _wearables:
            armor_bullets = armor_bullet_names(
                _wearables, ctx.get("tag_loc") or loc, _armor_cfg)

    mission_sep = f"\\n\\n<{mh_em}>{hdr_details}</{mh_em}>\\n"

    out: dict[str, str] = {}
    pu_missions_dir = records / "missionbroker" / "pu_missions"

    def _mission_enhancement(root: ET.Element, ambiguous_keys) -> str:
        return enhancements_mission(root, reputation_lookup,
                                    rep_xp_label=rep_xp_label,
                                    show_fields=_mdf,
                                    spawn_ambiguous_keys=ambiguous_keys)

    # One pass over the pu_missions XMLs (#522; see
    # _scan_pu_missions) gives their description entries plus everything the
    # title passes below read from them. #165: a single mission description
    # is often shared by many pu_missions XMLs with DIFFERENT hostile spawns
    # (every lawful AND unlawful salvage contract shares
    # `SalvageContractor_Description`, but only the unlawful ones spawn a
    # hostile wave). The shared body can't honestly show one count, so desc
    # keys whose hostile breakdown is inconsistent across the XMLs sharing
    # them have their Hostiles line suppressed (mirrors the [BP] -> [BP?]
    # demotion for heterogeneous shared titles).
    #
    # The title side (#31 Covalex repro): every contractgen variant of
    # `Covalex_HaulCargo_SingleToMulti_title` carries BP, but the same title
    # is referenced by 6 pu_missions XMLs whose desc tokens never appear in
    # any contractgen file, so those spawn paths run without BP; the
    # title-augment loop demotes [BP] → [BP?] from pu_scan.title_to_descs.
    _pu_files: list[Path] = (
        _index_rglob(xml_path_index, pu_missions_dir, records)
        if xml_path_index is not None and pu_missions_dir.exists()
        else (list(pu_missions_dir.rglob("*.xml")) if pu_missions_dir.exists() else [])
    )
    if pu_missions_dir.exists():
        pu_scan = _scan_pu_missions(pu_missions_dir, _pu_files, loc or {}, reputation_lookup,
                                    _mission_enhancement, mission_sep)
        out.update(pu_scan.descs)
    else:
        pu_scan = _PuMissionScan({}, set(), {}, set(), {}, [])
    spawn_ambiguous_descs = pu_scan.spawn_ambiguous_descs

    for mission_dir in [
        records / "entities" / "missions",
        records / "entities" / "contracts",
        records / "entities" / "jobterminal",
    ]:
        if mission_dir.exists():
            out.update(scan_entity_dir(
                mission_dir,
                lambda root: _mission_enhancement(root, spawn_ambiguous_descs),
                loc=loc, separator=mission_sep, capture_all=True,
                xml_path_index=xml_path_index, records_dir=records,
            ))

    logger.info(f"Finished missions scan ({len(out)} entries)")

    # Walk the parent `blueprintrewards/` directory (not just
    # `blueprintmissionpools/`) so the rglob in build_blueprint_pool_lookup
    # picks up CIG's 4.8-era sibling pool dirs (`48blueprints/`,
    # `xenothreat2rewards/`, `collectorwikelo/`). Pre-fix, ~1,400 PTU
    # BlueprintRewards references silently failed UUID resolution.
    pool_dir = records / "crafting" / "blueprintrewards"
    bp_dir   = records / "crafting" / "blueprints" / "crafting"
    # Only the XML walk is cached (per DataForge build): the pool names bake
    # in the English names, the components tags, placement and the annotate
    # toggle, so they are worked out from it on every run (#522).
    # Armor tags (#492) are added later still, when the bullets are written.
    blueprint_pools, pool_names = build_blueprint_pool_lookup(
        pool_dir, bp_dir, entity_names,
        entity_names_by_filename=entity_names_by_filename,
        entity_name_tags=effective_tags,
        name_tag_placement=comp_placement,
        name_fallback_tags=name_fallback_tags,
        forge_dir=forge_dir,
    )

    # One parse of each contractgen XML (and one template lookup) feeds
    # scan_contract_generators, the Battaglia RS-tag scan and the
    # calculated-reward diagnostic, which used to walk the files three times
    # (#522). The other two run on each root just before
    # scan_contract_generators sees it. Each keeps its own error handling:
    # a failure in either is held and raised where that scan's own call
    # used to raise it, and the walk is finished for them if
    # scan_contract_generators stops early on an error of its own.
    contractgen_dir = records / "contracts" / "contractgenerator"
    battaglia_mineable_rs: dict[str, str] = {}
    battaglia_mineable_rs_desc_ores: dict[str, list[str]] = {}
    _calc_reward_titles: set[str] = set()
    # The first error each of the two scans met, raised where that scan's own
    # call used to raise it. A scan that has failed is not run again.
    battaglia_error: Exception | None = None
    calc_reward_error: Exception | None = None
    _template_lookup: dict[str, tuple[str, str]] = {}
    _template_properties: dict = {}
    # The pu_missions records a released ContractLegacy offers, and every
    # title a contract generator names, released or not (#822).
    _offered_pu_missions: set[str] = set()
    _contractgen_titles: set[str] = set()
    if contractgen_dir.exists():
        _template_lookup = _build_template_lookup(
            contractgen_dir.parent / "contracttemplates",
            xml_path_index=xml_path_index, records_dir=records,
            properties=_template_properties,
        )

    def _contractgen_roots(xml_files):
        nonlocal battaglia_error, calc_reward_error
        try:
            for xml_file in xml_files:
                try:
                    root = _parse_xml_file(xml_file)
                except ET.ParseError:
                    continue
                if battaglia_error is None:
                    try:
                        _battaglia_mineable_rs_in(root, _template_lookup, battaglia_mineable_rs,
                                                  battaglia_mineable_rs_desc_ores)
                    except Exception as e:
                        battaglia_error = e
                if calc_reward_error is None:
                    try:
                        _calculated_reward_titles_in(root, _calc_reward_titles)
                    except Exception as e:
                        calc_reward_error = e
                _offered_pu_missions.update(_offered_broker_entries(root))
                for _param in root.iter("ContractStringParam"):
                    if _param.get("param") == "Title":
                        _contractgen_titles.add(_param.get("value", "").lstrip("@"))
                yield root
        except Exception as e:
            # Listing the files failed part-way, or lxml could not even read
            # one: scan_contract_generators logs it and stops, and the
            # Battaglia walk raised it out of the run.
            if battaglia_error is None:
                battaglia_error = e
            raise

    # The file list is asked for here, not inside the walk, so a listing
    # that fails outright ends the run before scan_contract_generators runs,
    # as its own listing did (it sat outside that scan's try).
    _roots = (
        _contractgen_roots(open_ahead(
            _indexed_xml_files(contractgen_dir, xml_path_index, records)))
        if contractgen_dir.exists() else iter(())
    )
    try:
        contractgen_missions, mission_blueprints, mission_bp_chance, mission_items = (
            scan_contract_generators(
                contractgen_dir, reputation_lookup, blueprint_pools, entity_names,
                xml_path_index=xml_path_index, records_dir=records,
                pool_names=pool_names,
                standings_lookup=standings_lookup,
                standing_track_lookup=standing_track_lookup,
                template_lookup=_template_lookup,
                template_properties=_template_properties,
                roots=_roots,
                reputation_scopes=read_reputation_scopes(records / "reputation" / "scopes"),
            )
        )
    except ContractScanFailed:
        # A listing that failed part-way stops the scan too, and ends the run as itself.
        if battaglia_error is not None:
            raise battaglia_error
        raise
    for _root in _roots:
        pass
    logger.info(f"Processed {len(contractgen_missions)} contract generator mission variants")
    if battaglia_error is not None:
        raise battaglia_error
    contractgen_missions, _board_descs = _board_reputation_only(contractgen_missions)
    # A description the board writes is the board's, not an old record's.
    for _desc_key in _board_descs:
        out.pop(_desc_key, None)

    pu_title_to_descs = pu_scan.title_to_descs
    # #102: desc keys belonging to cargo / delivery hauls. These award no
    # blueprints, so under a [BP]-tagged shared title the orphan-drop below
    # would otherwise delete their body and the haul would show no mission
    # info. Tracked here so the orphan-drop can spare them.
    pu_cargo_delivery_descs = pu_scan.cargo_delivery_descs

    mission_titles_augmented = 0
    # #412 investigation: contractgen-sourced titles (CareerContract/Contract,
    # this loop) whose variants all resolved success_xp to 0. The pu_missions
    # skip-reason diagnostic below (no_rep_data/no_base_title) only ever looks
    # at titles NOT in contractgen_missions (see its own "if title_key in
    # contractgen_missions: continue" guard), so a contractgen title that
    # scanned fine for blueprints but found no positive reward record was
    # previously invisible to both diagnostics -- it just silently carried no
    # rep tag with nothing logged anywhere. Tracked here, logged after the
    # loop, same shape as the pu_missions summary for easy comparison.
    contractgen_zero_xp_titles: list[str] = []
    # Shared memo for _expand_nested_route_vars: the same *Token var (e.g.
    # SingleToMultiToken) recurs across many titles and each expansion scans
    # every loc key for the suffix match.
    _route_expand_cache: dict = {}
    # Filled below, written by main() next to the mission INI.
    mission_bp_descs: dict = ctx.setdefault("mission_blueprint_descs", {})
    for title_key, variants in contractgen_missions.items():
        base_title = (loc or {}).get(title_key)
        is_discovered_title = not base_title
        if is_discovered_title:
            base_title = _humanize_key(title_key)

        seen_tiers: list[tuple[int, int, str, str]] = []
        for v in variants:
            tier = (v.success_xp, v.failure_xp, v.rank_name, v.rep_track)
            if tier not in seen_tiers:
                seen_tiers.append(tier)

        unique_xp = sorted(set(sxp for sxp, _, _, _ in seen_tiers))
        # For the title tag: only show a track suffix when every nonzero
        # tier agrees on one — a title spanning multiple tracks (rare) stays
        # silent here rather than risk showing the wrong one; the per-desc
        # body line below is always precise regardless.
        _nonzero_tier_tracks = {rt for sxp, _, _, rt in seen_tiers if sxp > 0 and rt}
        _title_track = next(iter(_nonzero_tier_tracks)) if len(_nonzero_tier_tracks) == 1 else ""
        has_blueprints = title_key in mission_blueprints
        _bp_variants = [v.has_bp for v in variants]
        _all_have_bp = has_blueprints and all(_bp_variants)
        # #341 follow-up: _all_have_bp only means every variant HAS a
        # BlueprintRewards pool, not that it always pays out -- the element
        # can carry its own chance="0.25"-style attribute (mirrors the
        # "X% chance" vs "Guaranteed" wording the mission DETAILS body
        # already derives from the same v.bp_chance field below). Title
        # tags never checked it, so a 100%-coverage-but-25%-chance mission
        # still read as the guaranteed [BP] while its own body said "25%
        # chance". Live repro: Rayari's RAIN_collectresources missions
        # (chance="0.25" in rayari_recoveritem.xml). NOT the Battaglia
        # missions #341 reports -- their data is chance="1" on every
        # variant, so their in-game non-payouts come from pool state (a
        # pool only pays blueprints the player doesn't own yet), which
        # static mission text can't express. A title only earns the
        # guarantee if every variant's own chance is 1.0 too.
        _all_bp_guaranteed = _all_have_bp and all(
            v.bp_chance >= 1.0 for v in variants if v.has_bp
        )

        # #102 / #31: a haul title's contractgenerator variants (CareerContract
        # blocks) can all carry BlueprintRewards, yet the SAME title is also
        # fronted by ContractLegacy blocks spawning pu_missions cargo/delivery
        # hauls that award no blueprints (Covalex: 16 BP-bearing career variants
        # vs 419 BP-less legacy hauls). Those haul descs survive the orphan-drop
        # below (kept so the haul still shows mission info), so a flat [BP] title
        # would sit over blueprint-less haul bodies and read as wrong in-game.
        # Detect the surviving no-BP cargo/delivery descs and demote [BP] to the
        # honest [BP?] (the 9-BP career bodies keep their full list either way).
        _cg_desc_keys = {v.desc_key for v in variants if v.desc_key}
        _surviving_no_bp_cargo = bool(
            (pu_cargo_delivery_descs & pu_title_to_descs.get(title_key, set()))
            - _cg_desc_keys
        )

        desc_bucket_has_bp: dict[str, bool] = {}
        desc_bucket_count: dict[str, int] = {}
        for v in variants:
            dk = v.desc_key
            if not dk:
                continue
            desc_bucket_has_bp[dk] = desc_bucket_has_bp.get(dk, False) or v.has_bp
            desc_bucket_count[dk] = desc_bucket_count.get(dk, 0) + 1
        _total_bucketed = sum(desc_bucket_count.values())
        _any_variant_has_bp = any(_bp_variants)
        _has_dominant_no_bp_bucket = _total_bucketed > 0 and any(
            not desc_bucket_has_bp[dk]
            and desc_bucket_count[dk] / _total_bucketed > 0.5
            for dk in desc_bucket_has_bp
        )
        _bp_partial = (
            has_blueprints and _any_variant_has_bp and not _has_dominant_no_bp_bucket
        )
        # Mission Titles tag feature (2.1, #166 successor): add the
        # pickup→dropoff route to haul/delivery/courier titles, placed per the
        # config (prepend/append/replace) BEFORE the [BP]/XP tags below.
        # Scoped by the key family; skipped when CIG's base title already shows
        # a route token so we don't double it. Route variables are read from the
        # mission's own desc bodies so the game is guaranteed to resolve them.
        _mt_cfg = tag_configs.get("mission_titles") or DEFAULT_TAG_CONFIGS.get("mission_titles")
        # #200 follow-up: optional stock-title shortening so the route plus
        # [BP]/XP tags don't overflow the contract list. Independent of the
        # route toggle; same key-family scope. Generalized to per-word/phrase
        # checkboxes (Cargo/Haul/Rank, Rank merged to one checkbox for both
        # contexts). Always called (not gated on any checkbox) because the
        # separator-after-Rank normalization is itself an independent,
        # always-on feature — the word/phrase toggles inside abbreviate_title
        # are what stay individually gated on `abbreviated_phrases`.
        _mt_phrases = getattr(_mt_cfg, "abbreviated_phrases", frozenset())
        if abbreviate_title and _is_route_title(title_key):
            base_title = abbreviate_title(
                base_title, _mt_phrases, getattr(_mt_cfg, "rank_separator", "dash"),
                getattr(_mt_cfg, "standardize_hauling_names", False),
            )
        augmented_title = base_title
        if (route_enabled(_mt_cfg) and _is_route_title(title_key)
                and not _title_has_route_token(base_title)):
            _route_descs = pu_title_to_descs.get(title_key, set()) | {
                v.desc_key for v in variants if v.desc_key
            }
            _route = _derive_route_fragment(
                [loc.get(dk) for dk in _route_descs], _mt_cfg, loc, _route_expand_cache
            )
            if _route and apply_mission_title:
                augmented_title = apply_mission_title(base_title, _route, _mt_cfg)
        if _show_title_tag("blueprint"):
            if _all_have_bp and _all_bp_guaranteed and not _surviving_no_bp_cargo:
                augmented_title += " <EM4>[BP]</EM4>"
            # The "not _all_bp_guaranteed" half of this elif is redundant
            # today: whenever _all_have_bp is True, every desc bucket has
            # has_bp True too, so _has_dominant_no_bp_bucket is always False
            # and _bp_partial is already unconditionally True -- it alone
            # would catch this branch. Spelled out explicitly anyway rather
            # than relying on that chain of implications, so this stays
            # correct even if _bp_partial's dominant-bucket heuristic is
            # ever reworked to no longer guarantee it.
            elif _bp_partial or (
                _all_have_bp and (_surviving_no_bp_cargo or not _all_bp_guaranteed)
            ):
                augmented_title += " <EM4>[BP?]</EM4>"
        # #158: ace-pilot flag. An AcePilotShip spawn group classifies as the
        # "Ace Pilots" hostile label (see _SPAWN_KEYWORD_TABLE). [ACE] when
        # every variant of this title spawns an ace for certain; [ACE?] when
        # only some do, or one comes only by chance (AcePilotChance_BP and
        # the like, _spawn_chances; a chance of 0 drops the group, so it adds
        # no tag). Mirrors [BP]/[BP?] for shared/ambiguous titles.
        if _show_title_tag("ace"):
            _ace = _ace_chances(variants)
            if _ace and all(c >= 1 for c in _ace):
                augmented_title += " <EM4>[ACE]</EM4>"
            elif any(_ace):
                augmented_title += " <EM4>[ACE?]</EM4>"
        nonzero_xp = [x for x in unique_xp if x > 0] if _show_title_tag("rep") else []
        # #412: every variant's success_xp resolved to 0 -- either this
        # title genuinely carries no reputation reward, or its reward record
        # uses a shape the two extractors above (ContractResult_
        # LegacyReputation / ContractResult_ScenarioProgress) don't
        # recognize. Checked against unique_xp (not nonzero_xp) so this
        # fires on the real zero-XP case even when the rep tag itself is
        # toggled off, since a disabled tag would make nonzero_xp always [].
        if _show_title_tag("rep") and not any(x > 0 for x in unique_xp):
            contractgen_zero_xp_titles.append(title_key)
        _rep_tag_suffix = (
            f" ({_title_track})" if _title_track and _show_title_tag("rep_track") else ""
        )
        if len(nonzero_xp) == 1:
            augmented_title += f" <EM4>[{nonzero_xp[0]:,} {rep_xp_label}{_rep_tag_suffix}]</EM4>"
        elif len(nonzero_xp) > 1:
            augmented_title += f" <EM4>[{min(nonzero_xp):,}\u2013{max(nonzero_xp):,} {rep_xp_label}{_rep_tag_suffix}]</EM4>"
        if _show_title_tag("rs"):
            _rs_tag = battaglia_mineable_rs.get(title_key)
            if _rs_tag:
                augmented_title += f" <EM4>{_rs_tag}</EM4>"
        out[title_key] = augmented_title
        mission_titles_augmented += 1

        unique_desc_keys: list[str] = []
        for v in variants:
            dk = v.desc_key
            # #151: a contract whose Description loc-key collides with its
            # Title key (CIG data quirk, e.g. eckhart_defendship_MRT
            # "Stop Attack") must never have the MISSION DETAILS / blueprint
            # body written onto the title — for a [BP] mission that body
            # clobbers the enhanced title with the full block in-game. The
            # title keeps its [BP]/XP tags (written above); the body is
            # dropped because there is no distinct key to hold it.
            if dk and dk != title_key and dk not in unique_desc_keys:
                unique_desc_keys.append(dk)
        # The [BP Complete] title tag's record of a blueprint mission's
        # descriptions (blueprint_meta.MISSION_BLUEPRINT_DESCS_FILE, which
        # says why it is a file). Only the contract data here knows which
        # descriptions a title has, so it is recorded now. Whether the
        # mission is complete is not: the app reads each description's
        # POTENTIAL BLUEPRINTS list from the loaded strings, so the tag
        # follows the Owned set with no new generation.
        if has_blueprints and unique_desc_keys:
            mission_bp_descs[title_key] = sorted(unique_desc_keys)

        for desc_key in unique_desc_keys:
            desc_variants = [v for v in variants if v.desc_key == desc_key]
            base_desc = loc.get(desc_key)
            if base_desc is None:
                # Synthesize from contract debug name in variant tuple
                contract_debug = next(
                    (v.bp_variant for v in desc_variants if v.bp_variant), ""
                )
                if contract_debug:
                    base_desc = _humanize_key(contract_debug)
                else:
                    base_desc = _humanize_key(desc_key)
            all_flags: list[str] = []
            agg_spawns = _empty_spawn_breakdown()
            all_difficulties: list[str] = []
            bp_variant_names: list[str] = []
            all_variants_have_bp = True
            any_variant_has_bp = False
            variant_bp_chance = 0.0
            desc_seen_tiers: list[tuple[int, int, str, str, int]] = []
            for v in desc_variants:
                for f in v.flags:
                    if f not in all_flags:
                        all_flags.append(f)
                _merge_spawn_breakdowns_max(agg_spawns, v.spawns)
                if v.difficulty and v.difficulty not in all_difficulties:
                    all_difficulties.append(v.difficulty)
                if v.has_bp:
                    any_variant_has_bp = True
                    variant_bp_chance = max(variant_bp_chance, v.bp_chance)
                    short_name = _variant_label_short(v.bp_variant)
                    if short_name and short_name not in bp_variant_names:
                        bp_variant_names.append(short_name)
                else:
                    all_variants_have_bp = False
                tier = (v.success_xp, v.failure_xp, v.rank_name, v.rep_track, v.guild_xp)
                if tier not in desc_seen_tiers:
                    desc_seen_tiers.append(tier)

            details_lines = []
            if _show("mission_type"):
                details_lines.append(f"<EM4>{_t('Mission Type')}:</EM4> {', '.join(_t(f) for f in all_flags) if all_flags else _t('Standard')}")
            if _show("difficulty") and all_difficulties:
                details_lines.append(f"<EM4>{_t('Difficulty (1-7)')}:</EM4> {all_difficulties[0]}")
            if _show("resource_signatures"):
                _rs_ores = battaglia_mineable_rs_desc_ores.get(desc_key)
                if _rs_ores:
                    details_lines.extend(_format_rs_details_lines(_rs_ores, loc))
            # With the tag tree the ships replace the Hostiles and Friendlies
            # counts, one heading per variant where they differ; objectives
            # stay a count.
            named_regions: set = set()
            roster_lines, cooldown_lines = _variant_detail_lines(
                desc_variants, _show("spawns") and bool(_SHIP_SPAWNS), _show("cooldown"),
                named_regions)
            if _show("spawns"):
                if _SHIP_SPAWNS:
                    details_lines.extend(roster_lines)
                    details_lines.extend(
                        _format_spawn_lines({SPAWN_OBJECTIVE: agg_spawns[SPAWN_OBJECTIVE]}))
                else:
                    details_lines.extend(_format_spawn_lines(agg_spawns))
            if _show("ace"):
                _ace_text = _ace_line_text(_ace_chances(desc_variants))
                if _ace_text:
                    details_lines.append(f"<EM4>{_t('Ace Pilot')}:</EM4> {_ace_text}")
            details_lines.extend(cooldown_lines)
            # A tier shows when it gives the faction or the guild anything,
            # and the guild's amount sits beside the faction's on its line
            # (#822), so each rank reads what it gives both.
            nonzero_tiers = [t for t in desc_seen_tiers if t[0] > 0 or t[4] > 0]
            if _show("reputation"):
                def _with_guild(line: str, gxp: int) -> str:
                    if gxp <= 0:
                        return line
                    guild = _rep_reward_line(_t("Guild"), f"{gxp:,}", rep_xp_label)
                    return f"{line} | {guild}" if line else guild

                def _faction_part(sxp: int, rn: str, rt: str) -> str:
                    return _rep_reward_line(rn, f"{sxp:,}", rep_xp_label, rt) if sxp > 0 else ""

                if len(nonzero_tiers) == 1:
                    sxp, fxp, rn, rt, gxp = nonzero_tiers[0]
                    details_lines.append(_with_guild(_faction_part(sxp, rn, rt), gxp))
                    if fxp < 0:
                        details_lines.append(
                            _rep_reward_line(_t("Failure Penalty"), f"{fxp:,}", rep_xp_label)
                        )
                elif len(nonzero_tiers) > 1:
                    ordered = sorted(nonzero_tiers, key=lambda t: (t[0], t[4]))
                    for i, (sxp, fxp, rn, rt, gxp) in enumerate(ordered, 1):
                        line = (
                            _rep_reward_line(rn if rn else f"{_t('Tier')} {i}", f"{sxp:,}",
                                             rep_xp_label, rt)
                            if sxp > 0 else ""
                        )
                        if fxp < 0 and line:
                            line += f" ({_t('Failure')}: {fxp:,})"
                        details_lines.append(_with_guild(line, gxp))

            sections: list[str] = [base_desc]
            if any_variant_has_bp and has_blueprints and _show("blueprints"):
                chance_pct = int(variant_bp_chance * 100)
                if all_variants_have_bp:
                    bp_header = (
                        f"<EM4>{_t('Blueprint Reward')}:</EM4> " + _t("{pct}% chance", pct=chance_pct)
                        if chance_pct < 100 else f"<EM4>{_t('Blueprint Reward')}:</EM4> {_t('Guaranteed')}"
                    )
                else:
                    variant_note = ", ".join(bp_variant_names) if bp_variant_names else _t("select variants")
                    bp_header = (f"<EM4>{_t('Blueprint Reward')}:</EM4> "
                                 + _t("{pct}% chance ({variants} only)", pct=chance_pct, variants=variant_note))
                details_lines.append(bp_header)

                pools_by_system = mission_blueprints.get(title_key, {})
                desc_systems = {v.system_name for v in desc_variants if v.has_bp}
                desc_pools = {s: by_pool for s, by_pool in pools_by_system.items() if s in desc_systems}
                if not desc_pools:
                    desc_pools = pools_by_system
                # Flatten the per-system, per-pool structure into one row per
                # (system, label) pair so equal-item-list pairs can dedupe
                # under one header (e.g. Stanton + Pyro both award the same
                # Rank0to1 pool → one "[Stanton, Pyro, Rank 0–1]" header
                # instead of two). The de-dup key is the item-list tuple as
                # before; only the header construction grows a label axis.
                # by_pool is keyed by pool_uuid (see _merge_blueprint_pool,
                # #360) so distinct pools sharing the same label still land
                # as separate fingerprints here instead of one merged blob.
                unique_fps: dict = {}
                for sys_name, by_pool in desc_pools.items():
                    for pool_label, items in by_pool.values():
                        fp = tuple(items)
                        unique_fps.setdefault(fp, []).append((sys_name, pool_label))
                bp_body_parts = _build_blueprint_body_parts(
                    unique_fps, _overrides_ok, armor_bullets, named_regions)
                # Join regional sub-sections with a blank line between them
                # (two `\n` literals = one empty line in CIG's renderer) so
                # the eye can tell adjacent [Pyro RegionA] / [Pyro RegionB]
                # / … blocks apart instead of running them together as one
                # wall of bullets. Single-pool missions only ever produce
                # one body part, so the extra newline is a no-op there.
                bp_body_separator = "\\n\\n" if len(bp_body_parts) > 1 else "\\n"
                sections.append(f"<{mh_em}>{hdr_blueprints}</{mh_em}>\\n" + bp_body_separator.join(bp_body_parts))

            if title_key in mission_items:
                item_list = "\\n".join(f"- {name}" for name in mission_items[title_key])
                sections.append(f"<{mh_em}>{hdr_items}</{mh_em}>\\n{item_list}")

            details_block = "\\n".join(details_lines)
            if details_block:
                sections.append(f"<{mh_em}>{hdr_details}</{mh_em}>\\n{details_block}")

            if any_variant_has_bp and has_blueprints and not all_variants_have_bp and _show("blueprints"):
                if bp_variant_names:
                    quoted = ", ".join(bp_variant_names)
                    if len(bp_variant_names) == 1:
                        sections.append(f"<EM4>? = only the {quoted} variant awards blueprints</EM4>")
                    else:
                        sections.append(f"<EM4>? = only the {quoted} variants award blueprints</EM4>")
                else:
                    sections.append("<EM4>? = only some variants award blueprints</EM4>")

            # The places of the regions the headers name, right after the
            # flavour text, so the reader meets them before any header does.
            regions_lines = _regions_block(named_regions)
            if regions_lines:
                sections.insert(1, "\\n".join(regions_lines))

            new_text = "\\n\\n".join(sections)
            new_has_bp = f"<{mh_em}>{hdr_blueprints}</{mh_em}>" in new_text
            existing = out.get(desc_key)
            if existing is None:
                out[desc_key] = new_text
            elif new_has_bp and f"<{mh_em}>{hdr_blueprints}</{mh_em}>" not in existing:
                logger.debug(
                    f"Upgrading desc_key {desc_key!r} — earlier title wrote "
                    f"without blueprints, title_key {title_key!r} has them"
                )
                out[desc_key] = new_text
            else:
                logger.debug(
                    f"Skipping shared desc_key {desc_key!r} for title_key {title_key!r}: "
                    f"already written by a prior title_key (likely a game-side data bug)"
                )

    # Orphan pu-only desc cleanup. CIG runs two parallel mission-generation
    # wrappers on the same title: modern ``CareerContract`` blocks (which
    # carry ``BlueprintRewards`` and feed ``mission_blueprints``) and older
    # ``ContractLegacy`` blocks (which point at pu_missions XMLs via
    # ``missionBrokerEntry`` and award no BP — every one of the 419
    # ContractLegacy entries in the dataset lacks the BlueprintRewards
    # element). When a single title has both, the pu_missions scan at the
    # top of this function emits a bare-MISSION-DETAILS desc for every
    # ContractLegacy-fronted pu_missions XML — including descs that the
    # contractgen loop never touches. Result: title carries [BP] (true for
    # all CC variants) but several of its descs show no POTENTIAL
    # BLUEPRINTS section, which reads to the user as a regression. Drop
    # those orphan descs entirely so the title's [BP] claim only attaches
    # to bodies that actually back it up. pu_only_descs for titles WITHOUT
    # BP are left alone — their desc body matching the title's silent
    # (no-BP) header is internally consistent.
    orphans_dropped = 0
    for _title_key, _variants in contractgen_missions.items():
        if _title_key not in mission_blueprints:
            continue
        _cg_descs = {v.desc_key for v in _variants if v.desc_key}
        for _orphan in pu_title_to_descs.get(_title_key, set()) - _cg_descs:
            # #102: keep cargo / delivery haul bodies. A haul awards no
            # blueprints, so under a [BP]-tagged shared title it would be
            # dropped here (the #31 fix) and show no mission info in-game.
            # Leaving the body is correct: the haul genuinely has no blueprints
            # section, and the title's [BP] reflects the sibling career contract.
            if _orphan in pu_cargo_delivery_descs:
                continue
            if out.pop(_orphan, None) is not None:
                orphans_dropped += 1
    if orphans_dropped:
        logger.info(
            f"Dropped {orphans_dropped} pu-only orphan desc entries "
            "from BP-tagged titles (ContractLegacy spawn paths that don't award BP)"
        )

    # XP for titles contractgen couldn't cover, from the pu_missions pass
    # at the top (pu_scan).
    pu_title_xps = pu_scan.title_xps
    # A title the contract generators name is theirs (#822): a pu_missions
    # record with that title counts only when a released ContractLegacy
    # offers it. The rest are left from the old mission broker, and gave
    # the title their amounts where its contracts give others or none: both
    # of Vaughn's rehire contracts are not for release, and the old record
    # tagged their title 250 Rep. A title only pu_missions names keeps them.
    pu_title_xps = {}
    for _title, _ref, _xp in pu_scan.title_xp_refs:
        if _title not in _contractgen_titles or _ref in _offered_pu_missions:
            pu_title_xps.setdefault(_title, []).append(_xp)

    # Optional trailing "(Track)" (issue #161's reputation-track suffix)
    # must not break this already-tagged guard, or the pu_missions-only pass
    # below re-appends its own XP tag onto a title the main loop already tagged.
    xp_tag_re = re.compile(r"<EM4>\[\d[\d,]*(?:[–\-]\d[\d,]*)?\s*\w+(?:\s*\([^)]*\))?\]</EM4>")
    _mt_cfg2 = tag_configs.get("mission_titles") or DEFAULT_TAG_CONFIGS.get("mission_titles")
    # #200 follow-up: cargo-size abbreviation, independent of the word/phrase
    # removal checkboxes — one "Shorten cargo sizes" master checkbox, not
    # per-size. Overrides the cargo-grade size words haul titles resolve
    # through ("Extra Small" -> "XS") at the loc-key level.
    _mt_sizes = getattr(_mt_cfg2, "shortened_sizes", frozenset())
    if _mt_sizes:
        _size_overrides = _size_abbreviation_overrides(loc, _mt_sizes)
        if _size_overrides:
            out.update(_size_overrides)
            logger.info(
                f"Abbreviated {len(_size_overrides)} cargo-grade size strings"
            )
    for title_key, xps in pu_title_xps.items():
        base_title = (loc or {}).get(title_key)
        if not base_title:
            base_title = _humanize_key(title_key)
        current = out.get(title_key, base_title)
        if xp_tag_re.search(current):
            continue
        # #200: pu-only haul/delivery/courier titles (ContractLegacy spawn
        # paths contractgen never covers, e.g. Covalex_HaulCargo_MultiToSingle)
        # get the same route + shortening treatment as the contractgen loop
        # above. Guarded to pure pu titles (not already in out) so a desc
        # entry sharing the key is never mangled.
        # Same "always call" rationale as the contractgen loop above — the
        # Rank separator is an independent always-on feature, not gated on
        # any checkbox.
        _mt2_phrases = getattr(_mt_cfg2, "abbreviated_phrases", frozenset())
        if title_key not in out and abbreviate_title and _is_route_title(title_key):
            current = abbreviate_title(
                current, _mt2_phrases, getattr(_mt_cfg2, "rank_separator", "dash"),
                getattr(_mt_cfg2, "standardize_hauling_names", False),
            )
        if (title_key not in out and route_enabled(_mt_cfg2)
                and _is_route_title(title_key)
                and not _title_has_route_token(base_title)):
            _route = _derive_route_fragment(
                [loc.get(dk) for dk in pu_title_to_descs.get(title_key, set())],
                _mt_cfg2, loc, _route_expand_cache
            )
            if _route and apply_mission_title:
                current = apply_mission_title(current, _route, _mt_cfg2)
        unique_xp = sorted(set(xps)) if _show_title_tag("rep") else []
        if len(unique_xp) == 1:
            current += f" <EM4>[{unique_xp[0]:,} {rep_xp_label}]</EM4>"
        elif len(unique_xp) > 1:
            current += f" <EM4>[{min(unique_xp):,}\u2013{max(unique_xp):,} {rep_xp_label}]</EM4>"
        out[title_key] = current
        mission_titles_augmented += 1

    logger.info(f"Augmented {mission_titles_augmented} mission titles with XP")

    titles_with_xp = {k for k in out if re.search(r'\[\d', out[k])}
    desc_keys = {k for k in out if k not in titles_with_xp}
    titles_skipped_no_xp = 0
    titles_skipped_reasons: dict[str, list[str]] = {
        "no_rep_data": [],
        "no_base_title": [],
    }
    for title_key, xp in pu_scan.xp_records:
        if title_key in out:
            continue
        if title_key in contractgen_missions:
            continue
        titles_skipped_no_xp += 1
        if xp is None:  # reading its XP failed; that file was skipped
            continue
        if xp <= 0:
            titles_skipped_reasons["no_rep_data"].append(title_key)
        elif not (loc or {}).get(title_key):
            titles_skipped_reasons["no_base_title"].append(title_key)

    logger.info(
        f"Mission XP coverage: {len(titles_with_xp)} titles augmented, "
        f"{len(desc_keys)} descriptions augmented, "
        f"{titles_skipped_no_xp} titles skipped"
    )
    for reason, keys in titles_skipped_reasons.items():
        if keys:
            logger.info(f"  Skipped ({reason}): {len(keys)} — e.g. {', '.join(keys[:5])}")

    # #412/#413: contractgen-sourced titles (see the loop above) that scanned
    # fine but resolved zero reputation reward from every variant -- distinct
    # from the pu_missions-only "no_rep_data" bucket above, which never looks
    # at contractgen titles at all.
    #
    # Investigating #413's own findings split this bucket further: every
    # title checked by hand across the largest clusters (shubin_rockcracker,
    # Hockrow_FacilityDelve, TheCollector, several Headhunters/Covalex
    # entries) turned out to genuinely carry no static reputation number --
    # either the contract only awards blueprints/items, or it uses
    # ContractResult_CalculatedReward, computed dynamically in-game with no
    # fixed value anywhere in the data. Neither case is a bug (a title here
    # is correctly showing no rep tag), so lumping both under one "zero XP"
    # label read as an open problem when it wasn't one. Split so a future
    # pass only needs to hand-check the (hopefully empty, or much smaller)
    # genuine "no reward" bucket instead of redoing this investigation.
    if contractgen_zero_xp_titles:
        # _calc_reward_titles came from the shared contractgen pass above.
        if calc_reward_error is not None:
            raise calc_reward_error
        _dynamic = [t for t in contractgen_zero_xp_titles if t in _calc_reward_titles]
        _no_reward = [t for t in contractgen_zero_xp_titles if t not in _calc_reward_titles]
        if _no_reward:
            logger.info(
                f"  Contractgen titles with no reputation reward: {len(_no_reward)} — "
                f"e.g. {', '.join(_no_reward[:5])}"
            )
        if _dynamic:
            logger.info(
                f"  Contractgen titles with a dynamically-calculated reward "
                f"(no static number exists to show): {len(_dynamic)} — "
                f"e.g. {', '.join(_dynamic[:5])}"
            )

    if _rs_ore_name_annotations:
        out.update(_build_mineable_rs_name_overrides(loc))

    return out


def _run_gen_commodity_journal(ctx: dict) -> tuple[dict[str, str], dict[str, str]]:
    records        = ctx["records"]
    scitem_dir     = ctx["scitem_dir"]
    entity_names   = ctx["entity_names"]
    loc            = ctx["loc"]
    xml_path_index = ctx.get("xml_path_index")
    tag_configs    = ctx.get("tag_configs") or {}
    mh             = ctx.get("mission_headers") or {}
    mh_em          = ctx.get("mission_header_em") or _DEFAULT_MISSION_HEADER_EM_TAG
    bp_dir         = records / "crafting" / "blueprints" / "crafting"
    carryables_dir = scitem_dir / "carryables"
    return scan_crafting_blueprints(bp_dir, carryables_dir, entity_names, loc,
                                    xml_path_index=xml_path_index, records_dir=records,
                                    tag_config=tag_configs.get("commodities"),
                                    blueprint_data_header=mh.get("blueprint_data", _DEFAULT_MISSION_HEADERS["blueprint_data"]),
                                    header_em_tag=mh_em,
                                    crafting_index=ctx.get("crafting_index"),
                                    crafting_order=ctx.get("crafting_order"),
                                    entity_names_by_filename=ctx.get("entity_names_by_filename"))


# ── Main ──────────────────────────────────────────────────────────────────────

class GenerationStopped(Exception):
    """A stop request ended the generation between two jobs: Smart Citizen
    is closing.

    Deliberately not a RuntimeError, like pak_extractor.ExtractionCancelled:
    this is not a failure at all, so no ``except RuntimeError`` anywhere may
    swallow or misreport it. EnhancementsGeneratorWorker catches it (by name,
    because it loads this module afresh for every run), logs at INFO and
    emits no error, because an ERROR record would fire the global
    ErrorDialogHandler on a window that is closing. No INI has been written
    when it is raised (lookup pickles may have been, each one whole): main()
    never checks for a stop once its write phase has begun."""


class ContractScanFailed(Exception):
    """More contracts were skipped than gave a variant, or the walk stopped on an
    error before any gave one (a total of 0), so the run fails.

    EnhancementsGeneratorWorker matches it by class name, as it does
    GenerationStopped, and words its own box from these fields in the selected
    language, so keep the name and the fields.
    """

    def __init__(self, skipped: int, total: int, first: str):
        super().__init__(
            f"{skipped} of {total} contracts could not be read. The first: {first}"
            if total else f"The contract scan stopped: {first}"
        )
        self.skipped = skipped
        self.total = total
        self.first = first


def main(base_ini_path: Path, forge_dir: Path | None = None,
         categories: set[str] | None = None,
         progress_callback: Optional[Callable[[int, int, str], None]] = None,
         max_workers: int = 6,
         patches_dir: Path | None = None,
         tag_configs: "dict | None" = None,
         annotate_mission_descs: bool = True,
         rep_xp_label: str = _DEFAULT_REP_XP_LABEL,
         mission_headers: dict[str, str] | None = None,
         mission_header_em_tag: str = _DEFAULT_MISSION_HEADER_EM_TAG,
         mission_detail_fields: dict | None = None,
         ships_per_type: "int | str" = _SHIPS_PER_TYPE_DEFAULT,
         mission_title_tags: dict | None = None,
         stats_prepend: bool = False,
         standardize_earnable_ship_names: bool = False,
         rs_ore_name_annotations: bool = True,
         english_base_ini_path: Path | None = None,
         should_cancel: Optional[Callable[[], bool]] = None,
         language: str | None = None) -> None:
    """Generate the enhancement INIs for *categories* (None means all) beside
    *base_ini_path*.

    *should_cancel* is asked between jobs: after each parse, after the XML
    path index, before each lookup and each generator, and once more just
    before the write phase. When it returns True, main() raises
    GenerationStopped and has written no INI. It is never asked once the
    write phase has begun, so a run that reached it writes every INI. The
    lookups and generators are checked one by one only on the serial path,
    the one the GUI always takes (its worker passes max_workers=1); with a
    pool (CLI and tests) only the check before the write phase applies.
    None, the default, never stops.

    *language* is the app folder name of the language the added text is
    written in (``languages/<language>/enhancements.json``, #579). None, the
    default, takes it from a ``cache/lang/<language>/base.ini`` path, so a
    CLI run over a translated base.ini writes that language too, and English
    otherwise.
    """
    import sys as sys_mod
    # Deferred import — the script is loaded by both the app worker (where
    # src.utils is on the path) and as a standalone CLI, so we swallow an
    # ImportError and run without a sink if the module isn't reachable.
    try:
        from src.utils.progress_sink import ProgressSink
        _sink = ProgressSink(callback=progress_callback)
    except ImportError:
        _sink = None

    def _flush():
        if sys_mod.stdout is not None:
            sys_mod.stdout.flush()
        if sys_mod.stderr is not None:
            sys_mod.stderr.flush()

    def _tick(message: str) -> None:
        """Mark a phase boundary: log, flush stdout, advance the progress sink."""
        logger.info(f"CHECKPOINT: {message}")
        _flush()
        if _sink is not None:
            _sink.advance(message=message)

    def _want(cat: str) -> bool:
        """Return True if *cat* should be generated (None means all)."""
        return categories is None or cat in categories

    def _stop_if_asked(where: str) -> None:
        """End the run here if a stop was requested. Only ever called
        between jobs and before the write phase, never inside it."""
        if should_cancel is not None and should_cancel():
            logger.info(f"Stop requested: ending the generation {where}")
            _flush()
            raise GenerationStopped(where)

    logger.info("=== SC Enhancements INI Generator (DataForge edition) ===")
    # The generated text's language (#579): None or "english" writes English.
    if language is None and Path(base_ini_path).parent.parent.name == "lang":
        language = Path(base_ini_path).parent.name
    _set_text_language(language)
    if _TEXT:
        logger.info(f"Generated text: {len(_TEXT):,} translated texts for {language}")
    if categories is not None:
        logger.info(f"Selective generation: {', '.join(sorted(categories))}")
    _flush()


    # Write output alongside the input base.ini. The module-level
    # OUTPUT_DIR constant is only used as a last-ditch fallback — it's
    # derived from the Windows "Personal" shell-folder key at import time
    # and therefore doesn't honor the AppSettings.USER_DATA_DIR override
    # (e.g. users who moved their data off a OneDrive-synced Documents).
    # Keying off base_ini_path.parent makes this script self-consistent
    # whether invoked from the CLI or from EnhancementsGeneratorWorker,
    # and keeps the cache co-located with the source data it reads.
    output_dir = base_ini_path.parent if base_ini_path.parent.exists() else OUTPUT_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    # ── Parse base.ini ─────────────────────────────────────────────────────────
    if not base_ini_path.exists():
        raise FileNotFoundError(f"base.ini not found at {base_ini_path}")
    loc = parse_ini(base_ini_path)
    logger.info(f"Loaded {len(loc):,} localization keys")
    _flush()
    _stop_if_asked("after parsing base.ini")

    # English loc for annotation-side consumers (#30, option A). Tags,
    # entity names, standings, and blueprint lists deliberately stay
    # English whatever language *base_ini_path* holds — both because the
    # structured fields they parse ("Size:", "Class:") only exist in the
    # English text, and because several of those consumers are pickle-
    # cached without a language key, so they must be language-independent.
    # When no English path is supplied (CLI runs) the input loc is assumed
    # English, preserving pre-#30 behaviour.
    en_loc = loc
    # Appended to the extra_key of every pickle built from en_loc when the
    # English base.ini was asked for but is missing, so a run that fell back
    # to its own language never leaves those language-blind pickles for the
    # next English run to reuse: that run sees a different key and rebuilds.
    # Only standings is built from en_loc now: scitem_lookups and
    # blueprint_pools hold XML facts alone, and their names are resolved
    # through en_loc on every run (#522).
    en_loc_cache_mark = ""
    if english_base_ini_path is not None:
        english_base_ini_path = Path(english_base_ini_path)
        if english_base_ini_path != base_ini_path:
            if english_base_ini_path.exists():
                en_loc = parse_ini(english_base_ini_path)
                logger.info(f"Loaded {len(en_loc):,} English keys for annotation lookups")
            else:
                # Names this run's own base.ini, so two languages that both
                # fell back never share a key either.
                en_loc_cache_mark = f"|en_loc=fallback:{base_ini_path}"
                logger.warning(
                    f"English base.ini not found at {english_base_ini_path}: tags, "
                    "entity names and blueprint lists use this run's language until "
                    "it is extracted again."
                )
    _stop_if_asked("after parsing the English base.ini")

    # ── Check DataForge cache ─────────────────────────────────────────────────
    # Long-path-prefix once here so every downstream path derived from
    # forge_dir/records (the whole rest of this function, plus every helper
    # it calls with forge_dir/records) inherits long-path safety — see the
    # win_long_path import comment near the top of this file.
    forge_dir = Path(win_long_path(forge_dir))
    records = forge_dir / DATAFORGE_RECORDS_SUBPATH
    if not forge_dir.exists() or not records.exists():
        raise FileNotFoundError(
            f"DataForge cache not found at {forge_dir}\n"
            "Run 'Extract DataForge' in the app first (Enhancements tab)."
        )

    # ── XML path index ────────────────────────────────────────────────────────
    # Single rglob of the entire records tree, cached per DataForge version.
    # All subsequent directory walks use _index_rglob() against this dict
    # instead of repeated OS rglob calls.
    xml_path_index: dict = _cached_lookup(
        forge_dir, "xml_path_index",
        lambda: _build_xml_path_index(records),
        # It holds full paths (#663). A cache that was moved or copied (a portable
        # build's data folder) would read its XMLs where they used to be.
        extra_key=str(records),
    )
    logger.info(f"XML path index: {sum(len(v) for v in xml_path_index.values()):,} files across {len(xml_path_index):,} dirs")
    # None, which reads every record that has a file from it, when the caller
    # does not say what it patched (the command line).
    patched_records = None if patches_dir is None else patch_targets(patches_dir)
    _flush()
    _stop_if_asked("after the xml_path_index")

    # ── Estimate total phases for determinate progress ────────────────────────
    # One tick per logical phase. The sink caps at total, so over-counting is
    # safer than under-counting.
    need_mag = _want("ship_weapon_descs") or _want("fps_weapon_descs")
    need_names = _want("mission_rewards") or _want("commodity_crafting") or _want("journal")
    need_ammo = _want("ship_weapon_descs") or _want("fps_weapon_descs")
    # #492: the wearables index is loaded once per run and shared by the armor
    # name tags (Gear) and the armor bullets in mission descriptions, so two
    # generators never write wearables.pkl at the same time. Only needed
    # while the armor tag is on.
    need_wearables = _armor_tag_cfg(tag_configs) is not None and (
        _want("fps_weapon_descs") or (_want("mission_rewards") and annotate_mission_descs))
    phase_total = (
        1  # base.ini parsed
        + (1 if need_ammo else 0)
        + (1 if need_wearables else 0)
        + (1 if need_mag or need_names else 0)
        + (1 if _want("component_descs") else 0)
        + (1 if _want("missile_enhancements") else 0)
        + (1 if _want("ship_weapon_descs") else 0)
        + (2 if _want("fps_weapon_descs") else 0)  # FPS weapons, armor tags
        + (2 if _want("ship_descs") else 0)  # controller+armor lookup, scan
        + (4 if _want("mission_rewards") else 0)  # rep lookup, scan, bp pools, contractgen+XP
        + (1 if _want("commodity_crafting") or _want("journal") else 0)
        + (1 if _want("medical_consumables") else 0)
        + 1  # write files
    )
    if _sink is not None:
        _sink.set_total(phase_total)
    _tick(f"Loaded base.ini ({len(loc):,} keys)")

    # ── Build of independent lookups (Group A) ────────────────────────────────
    # vehicle_ammo, fps_ammo, scitem_lookups, controller_lookup, armor_lookup,
    # and reputation_lookup have no cross-dependencies and are dominated by
    # XML parse + file I/O. They run in a thread pool when it would get more
    # than one worker, min(max_workers, number of lookups), and inline
    # otherwise (always in the GUI, whose worker passes max_workers=1, #389).
    # Builders are pure: each returns a dict that is never mutated again, so
    # thread-safe by construction. _cached_lookup writes to per-name pickle
    # files, so parallel cache writes don't collide.
    vehicle_ammo: dict = {}
    fps_ammo: dict = {}
    mag_lookup: dict = {}
    entity_names: dict[str, str] = {}
    entity_names_by_filename: dict[str, str] = {}
    entity_name_tags: dict[str, str] = {}
    controller_lookup: dict = {}
    armor_lookup: dict = {}
    reputation_lookup: dict[str, int] = {}
    standings_lookup: dict[str, str] = {}
    standing_track_lookup: dict[str, str] = {}
    wearables: list | None = None

    # Components Tag Builder config — drives the [CLASS-Sx-grade] tags that
    # build_scitem_lookups renders into entity_name_tags (and so into the
    # POTENTIAL BLUEPRINTS list entries). Only the XML facts behind them are
    # pickled, per DataForge build, so a config change re-renders the tags
    # instead of re-parsing every scitem XML (#522).
    _components_cfg = (tag_configs or {}).get("components") or DEFAULT_TAG_CONFIGS.get("components")

    def _build_scitem_pair():
        return build_scitem_lookups(
            records / "entities" / "scitem", en_loc,
            xml_path_index=xml_path_index, records_dir=records,
            tag_config=_components_cfg, forge_dir=forge_dir, patched=patched_records,
        )

    def _build_reputation():
        rewards_dir = records / "reputation" / "rewards"
        def _builder() -> dict[str, int]:
            out: dict[str, int] = {}
            xml_files = [f for folder in REPUTATION_REWARD_FOLDERS
                         for f in (rewards_dir / folder).rglob("*.xml")]
            for xml_file in open_ahead(xml_files):
                try:
                    root = ET.parse(xml_file).getroot()
                    uuid = root.get("__ref")
                    rep_amount = root.get("reputationAmount")
                    if uuid and rep_amount:
                        try:
                            out[uuid] = int(float(rep_amount))
                        except (ValueError, TypeError):
                            pass
                except ET.ParseError:
                    continue
            return out
        return _cached_lookup(forge_dir, "reputation", _builder)

    lookup_jobs: dict[str, Callable] = {}
    if need_ammo:
        lookup_jobs["vehicle_ammo"] = lambda: build_ammo_lookup(
            records / "ammoparams" / "vehicle", xml_path_index=xml_path_index, records_dir=records)
        lookup_jobs["fps_ammo"]     = lambda: build_ammo_lookup(
            records / "ammoparams" / "fps", xml_path_index=xml_path_index, records_dir=records)
    if need_mag or need_names:
        lookup_jobs["scitem"] = _build_scitem_pair
    if _want("ship_descs"):
        lookup_jobs["controller"] = lambda: build_controller_lookup(records / "entities" / "scitem" / "ships" / "controller")
        lookup_jobs["armor"]      = lambda: build_armor_lookup(records / "entities" / "scitem" / "ships" / "armor")
    if _want("mission_rewards"):
        lookup_jobs["reputation"] = _build_reputation
    if need_wearables:
        # Not "armor": that key is the ship armor lookup above.
        lookup_jobs["wearables"] = lambda: _load_wearables(
            records, forge_dir, xml_path_index, patched_records)

    def _build_standings():
        """Single walk over reputation/standings XMLs building two dicts at
        once: UUID -> rank display name (e.g. "Security Trainee") and UUID ->
        the reputation TRACK that rank belongs to (e.g. "Security",
        "Contractor", "Bounty Hunting") — two derived views of the same
        displayName attribute. Used to be two separate _cached_lookup jobs
        that each walked and parsed every standings XML on their own; same
        UUID/displayName pair read twice per cache build for no reason, and
        two independent dicts built from the same source risked drifting
        apart. Mirrors _build_scitem_pair below for the same "one XML walk,
        several derived dicts" shape.

        Some factions have multiple reputation tracks (Foxwell Enforcement
        shows separate "Security" and "Standing" columns in-game); which
        track a mission feeds isn't obvious from its type or name alone (a
        ship-combat "Security Patrol" contract actually feeds the generic
        Contractor/Standing track, while the satellite-scan "Destroy Data
        Skimmers" contract feeds Security) — see issue #161.

        Every standing rank's ``displayName`` loc key encodes its track as
        the token right after the ``RepStanding_``/``RepScope_`` prefix
        (``RepStanding_Security_Rank0``, ``RepScope_Contractor_Rank3``);
        that token's ``RepScope_<track>_Name`` key gives the clean label
        already used by the in-game Reputation Manager UI.
        """
        standings_dir = records / "reputation" / "standings"
        def _builder() -> tuple[dict[str, str], dict[str, str]]:
            rank_out: dict[str, str] = {}
            track_out: dict[str, str] = {}
            if not standings_dir.exists():
                return rank_out, track_out
            for xml_file in open_ahead(list(standings_dir.rglob("*.xml"))):
                try:
                    root = ET.parse(xml_file).getroot()
                    uuid = root.get("__ref")
                    display_name = root.get("displayName", "")
                    if not uuid or not display_name.startswith("@"):
                        continue
                    loc_key = display_name.lstrip("@")
                    resolved = (en_loc or {}).get(loc_key, "")
                    if resolved:
                        rank_out[uuid] = resolved
                    m = _REP_TRACK_PREFIX_RE.match(loc_key)
                    if m:
                        family = m.group(1)
                        track_name = (
                            (en_loc or {}).get(f"RepScope_{family}_Name")
                            or (en_loc or {}).get(f"RepScope_{family}_Name,P")
                            or family
                        )
                        track_out[uuid] = track_name
                except ET.ParseError:
                    continue
            return rank_out, track_out
        return _cached_lookup(forge_dir, "standings", _builder, extra_key=en_loc_cache_mark)

    if _want("mission_rewards"):
        lookup_jobs["standings"] = _build_standings

    if lookup_jobs:
        if min(max_workers, len(lookup_jobs)) == 1:
            # A pool of one adds no parallelism, and #389 traced a native heap
            # corruption (0xC0000374) to a QThread nesting a pool thread that
            # runs lxml parsing. EnhancementsGeneratorWorker always passes
            # max_workers=1, so this is the path a normal GUI run takes.
            logger.info(f"Building {len(lookup_jobs)} lookup(s) serially…")
            _flush()
            results = {}
            for name, fn in lookup_jobs.items():
                _stop_if_asked(f"before the {name} lookup")
                results[name] = fn()
        else:
            logger.info(f"Building {len(lookup_jobs)} lookups in parallel (workers={min(max_workers, len(lookup_jobs))})…")
            _flush()
            with ThreadPoolExecutor(max_workers=min(max_workers, len(lookup_jobs)),
                                    thread_name_prefix="lookup") as pool:
                futures = {name: pool.submit(fn) for name, fn in lookup_jobs.items()}
                results = {name: fut.result() for name, fut in futures.items()}

        if "vehicle_ammo" in results:
            vehicle_ammo = results["vehicle_ammo"]
            fps_ammo     = results["fps_ammo"]
            logger.info(f"Vehicle ammo: {len(vehicle_ammo)} records, FPS ammo: {len(fps_ammo)} records")
            _tick("Built ammo lookups")
        if "scitem" in results:
            mag_lookup, entity_names, entity_names_by_filename, entity_name_tags = results["scitem"]
            logger.info(
                f"Magazine lookup: {len(mag_lookup)} entries, "
                f"Entity names: {len(entity_names)} entries, "
                f"Entity-name-by-filename fallback: {len(entity_names_by_filename)} entries, "
                f"Entity name-tags: {len(entity_name_tags)} entries"
            )
            _tick("Built scitem lookups")
        if "controller" in results:
            controller_lookup = results["controller"]
            armor_lookup      = results["armor"]
            logger.info(f"Controllers: {len(controller_lookup)}, Armors: {len(armor_lookup)}")
            _tick("Built ship controller + armor lookups")
        if "reputation" in results:
            reputation_lookup = results["reputation"]
            logger.info(f"Loaded {len(reputation_lookup)} reputation reward definitions")
            _tick("Built reputation lookup")
        if "standings" in results:
            standings_lookup, standing_track_lookup = results["standings"]
            logger.info(
                f"Loaded {len(standings_lookup)} reputation standing definitions, "
                f"{len(standing_track_lookup)} reputation track definitions"
            )
            _tick("Built standings + track lookups")
        if "wearables" in results:
            wearables = results["wearables"]
            logger.info(f"Wearables index: {len(wearables or [])} entities")
            _tick("Built wearables index")

    # ── Output-file generators ────────────────────────────────────────────────
    # Generators run in a thread pool when it would get more than one worker,
    # min(max_workers, number of generators), and inline otherwise (always in
    # the GUI, #389). Each is a
    # module-level function (not a closure) receiving shared read-only state
    # via a context dict. Internal sub-phases within each generator stay
    # serial since each step consumes the prior step's in-memory result.
    # Across generators there is no shared mutable state, so they run safely
    # on independent threads.
    ships_scitem = records / "entities" / "scitem" / "ships"
    scitem_dir   = records / "entities" / "scitem"

    ctx = {
        "records":           records,
        "forge_dir":         forge_dir,
        "scitem_dir":        scitem_dir,
        "ships_scitem":      ships_scitem,
        "loc":               loc,
        "tag_loc":           en_loc,
        "entity_names":      entity_names,
        "entity_names_by_filename": entity_names_by_filename,
        "entity_name_tags":  entity_name_tags,
        "mag_lookup":        mag_lookup,
        "vehicle_ammo":      vehicle_ammo,
        "fps_ammo":          fps_ammo,
        "controller_lookup": controller_lookup,
        "armor_lookup":      armor_lookup,
        "reputation_lookup": reputation_lookup,
        "standings_lookup":  standings_lookup,
        "standing_track_lookup": standing_track_lookup,
        "wearables":         wearables,
        "xml_path_index":    xml_path_index,
        "tag_configs":       tag_configs or {},
        "annotate_mission_descs": bool(annotate_mission_descs),
        "rep_xp_label":      rep_xp_label or _DEFAULT_REP_XP_LABEL,
        "mission_headers":   mission_headers or dict(_DEFAULT_MISSION_HEADERS),
        "mission_header_em": mission_header_em_tag or _DEFAULT_MISSION_HEADER_EM_TAG,
        "mission_detail_fields": mission_detail_fields or {},
        "ships_per_type": ships_per_type,
        "mission_title_tags": mission_title_tags or {},
        "stats_prepend":     bool(stats_prepend),
        "rs_ore_name_annotations": bool(rs_ore_name_annotations),
        # Filled by the commodity/journal generator for the SCO drawer.
        "crafting_index":    {},
        "crafting_order":    {},
        # Filled by the missions generator for the [BP Complete] title tag.
        "mission_blueprint_descs": {},
    }

    gen_jobs: dict[str, Callable] = {}
    if _want("component_descs"):      gen_jobs["components"]        = _run_gen_components
    if _want("missile_enhancements"): gen_jobs["missiles"]          = _run_gen_missiles
    if _want("ship_weapon_descs"):    gen_jobs["ship_weapons"]      = _run_gen_ship_weapons
    if _want("fps_weapon_descs"):     gen_jobs["fps_weapons"]       = _run_gen_fps_weapons
    if _want("fps_weapon_descs"):     gen_jobs["armor"]             = _run_gen_armor
    if _want("ship_descs"):           gen_jobs["ships"]             = _run_gen_ships
    if _want("mission_rewards"):      gen_jobs["missions"]          = _run_gen_missions
    if _want("commodity_crafting") or _want("journal"):
                                      gen_jobs["commodity_journal"] = _run_gen_commodity_journal
    if _want("medical_consumables"): gen_jobs["medical_consumables"] = enhancements_medical_consumables

    out_components:  dict[str, str] = {}
    out_missiles:    dict[str, str] = {}
    out_ship_weapons: dict[str, str] = {}
    out_fps_weapons: dict[str, str] = {}
    out_armor:       dict[str, str] = {}
    out_ships:       dict[str, str] = {}
    out_missions:    dict[str, str] = {}
    out_commodities: dict[str, str] = {}
    out_journal:     dict[str, str] = {}
    # Not out_medical_consumables: CodeQL reads "medical" in a name as private
    # health data, and flagged write_ini's #624 warnings for logging the pens'
    # loc keys (py/clear-text-logging-sensitive-data).
    out_curelife_pens: dict[str, str] = {}

    if gen_jobs:
        n_workers = min(max_workers, len(gen_jobs))
        gen_results: dict = {}
        if n_workers == 1:
            # Same reason as the lookup pool above (#389): a pool of one adds
            # no parallelism, so run the generators inline.
            logger.info(f"Running {len(gen_jobs)} output generator(s) serially…")
            _flush()
            for name, fn in gen_jobs.items():
                _stop_if_asked(f"before the {name} generator")
                gen_results[name] = fn(ctx)
                _tick(f"Finished {name}")
        else:
            logger.info(f"Running {len(gen_jobs)} output generators in parallel (workers={n_workers}, pool=thread)…")
            _flush()
            with ThreadPoolExecutor(max_workers=n_workers,
                                    thread_name_prefix="gen") as pool:
                futs = {name: pool.submit(fn, ctx) for name, fn in gen_jobs.items()}
                for name, fut in futs.items():
                    gen_results[name] = fut.result()
                    _tick(f"Finished {name}")

        for name, result in gen_results.items():
            if name == "components":          out_components   = result
            elif name == "missiles":          out_missiles     = result
            elif name == "ship_weapons":      out_ship_weapons = result
            elif name == "fps_weapons":       out_fps_weapons  = result
            elif name == "armor":             out_armor        = result
            elif name == "ships":             out_ships        = result
            elif name == "missions":          out_missions     = result
            elif name == "commodity_journal": out_commodities, out_journal = result
            elif name == "medical_consumables": out_curelife_pens = result

    # ── Apply loc-string workarounds for CIG data bugs ────────────────────────
    # XML patches we ran before this script realigned the enhancement
    # generator's bookkeeping, but the game reads contract Title/Description
    # pointers directly from Data.p4k at runtime — so a CIG bug where a
    # contract's Description points at the wrong loc key still misroutes the
    # in-game display. Appending the intended desc's content onto the loc key
    # the game actually reads works around that.
    if patches_dir is not None:
        try:
            from src.utils.dataforge_patcher import (
                load_locstring_workarounds,
                apply_locstring_workarounds,
            )
            workarounds = load_locstring_workarounds(patches_dir)
            if workarounds:
                total_applied = 0
                for out_dict in (out_missions, out_components, out_ship_weapons,
                                 out_fps_weapons, out_armor, out_ships, out_missiles,
                                 out_commodities, out_journal, out_curelife_pens):
                    total_applied += apply_locstring_workarounds(out_dict, workarounds)
                logger.info(
                    f"Loc-string workarounds: {total_applied}/{len(workarounds)} applied"
                )
                _flush()
        except ImportError:
            logger.debug("src.utils.dataforge_patcher unavailable; skipping workarounds")

    # The last point a stop is honoured. From here every INI is written, so
    # a run that got this far certifies a whole set: a stop requested during
    # the writes waits for them.
    _stop_if_asked("before writing")

    # ── Write output ──────────────────────────────────────────────────────────
    logger.info("Writing output files…")
    _flush()
    if _want("ship_descs"):
        if standardize_earnable_ship_names:
            applied = {k: v for k, v in EARNABLE_SHIP_NAME_OVERRIDES.items() if v}
            out_ships.update(applied)
            logger.info(f"Earnable ship name overrides: applied {len(applied)} entries")
        write_ini(output_dir / "ships_desc_enhancements.ini",       out_ships)
    if _want("component_descs"):
        write_ini(output_dir / "components_desc_enhancements.ini",  out_components)
    if _want("ship_weapon_descs"):
        write_ini(output_dir / "ship_weapons_desc_enhancements.ini",out_ship_weapons)
    if _want("fps_weapon_descs"):
        # #492: the armor weight tags share the Gear file rather than getting
        # their own, so an upgrade has no missing INI to prompt about. The two
        # never share a key (weapon item_Desc* vs armor item_Name*).
        write_ini(output_dir / "fps_weapons_desc_enhancements.ini",
                  {**out_fps_weapons, **out_armor})
    if _want("mission_rewards"):
        write_ini(output_dir / "mission_rewards_enhancements.ini", out_missions,
                  contract_texts=True)
        # Beside the INI and from the same run, so the record never names
        # descriptions an older INI wrote. This is the only place the record
        # is written; the app only reads it.
        if MISSION_BLUEPRINT_DESCS_FILE:
            write_mission_blueprint_descs(
                output_dir / MISSION_BLUEPRINT_DESCS_FILE, ctx["mission_blueprint_descs"],
            )
    if _want("commodity_crafting"):
        write_ini(output_dir / "commodity_crafting_enhancements.ini", out_commodities)
    if _want("journal"):
        write_ini(output_dir / "journal_enhancements.ini", out_journal)
    if _want("missile_enhancements"):
        write_ini(output_dir / "missile_enhancements.ini", out_missiles)
    if _want("medical_consumables"):
        write_ini(output_dir / "medical_consumables_enhancements.ini", out_curelife_pens)
    # Written whenever the job ran, empty or not, so a stale index never
    # outlives the INIs it was built with.
    if "commodity_journal" in gen_jobs and CRAFTING_INDEX_FILE:
        write_crafting_index(output_dir / CRAFTING_INDEX_FILE, ctx["crafting_index"],
                             ctx["crafting_order"])

    total = (len(out_ships) + len(out_components) + len(out_ship_weapons) +
             len(out_fps_weapons) + len(out_armor) + len(out_missions) + len(out_commodities) +
             len(out_journal) + len(out_missiles) + len(out_curelife_pens))
    logger.info(f"Done — {total:,} total stat entries written to {output_dir}")
    _tick("Wrote all output files")
    if _sink is not None:
        _sink.flush()


if __name__ == "__main__":
    base_ini  = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_BASE_INI
    forge_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_FORGE_DIR
    main(base_ini, forge_dir)
