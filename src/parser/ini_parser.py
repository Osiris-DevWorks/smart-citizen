"""INI file parser for localization strings."""
import logging
from collections import Counter, namedtuple
from pathlib import Path
from typing import Dict, List, Optional, Set

from src.models.string_model import CATEGORY_MISSIONS, StringEntry
from src.merger.ini_merger import merge_sources_by_hierarchy
from src.utils.ini_io import read_ini_text
from src.utils.perf import timed

logger = logging.getLogger(__name__)

# A user.ini a load could not read (#700): its path, and Windows' reason.
UnreadUserIni = namedtuple("UnreadUserIni", ["path", "reason"])


@timed
def parse_ini_file(path: str | Path, *, strip_values: bool = True) -> Dict[str, str]:
    """Parse INI file line-by-line, preserving efficiency.

    Strips any comma-based metadata suffix from keys (e.g., "key,P" → "key").
    This ensures keys from different sources (especially downloaded base.ini) are
    normalized and don't get written with unwanted suffixes.

    Args:
        path: Path to INI file
        strip_values: When True (default, for base.ini / enhancements) the
            value is whitespace-stripped. Pass False for ``user.ini`` so
            values round-trip verbatim — the favourite prefix can be a
            single space (the "invisible" sort-to-top marker), and stripping
            would silently delete it, dropping the favourite on reload
            (issue #100).

    Returns:
        Dictionary of key-value pairs
    """
    path = Path(path)

    if not path.exists():
        return {}

    try:
        # read_ini_text (#251) tolerates non-UTF-8 content; the previous
        # strict streaming decode raised mid-iteration and the except below
        # silently truncated the result at the first bad byte.
        return parse_ini_text(read_ini_text(path), strip_values=strip_values)
    except Exception as e:
        logger.warning(f"Error parsing INI file {path}: {e}")
        return {}


def read_user_ini(path: str | Path) -> Dict[str, str]:
    """user.ini's overrides, their values kept as they are (#100), for a load
    that must know whether it read them (#700).

    A file that is not there holds no edits. One that is there and cannot be
    read (another program holds it, a share dropped for a moment) raises the
    OSError, where ``parse_ini_file`` reads it as empty: taken for a user.ini
    with no edits, it was saved over with the table's edits alone.
    """
    try:
        text = read_ini_text(Path(path))
    except FileNotFoundError:
        return {}
    return parse_ini_text(text, strip_values=False)


def parse_ini_text(text: str, *, strip_values: bool = True) -> Dict[str, str]:
    """Parse INI *text* as ``parse_ini_file`` parses a file's, for text
    already in memory, such as the user.ini Import Settings writes (#531).
    A leading BOM is dropped, as the file reader drops it."""
    result = {}
    if text.startswith("\ufeff"):
        text = text[1:]

    # split('\n') + rstrip('\r'), NOT str.splitlines(): splitlines also
    # breaks on U+2028/U+0085 etc., which a loc value could legitimately
    # contain — file iteration never split on those and neither do we.
    for line in text.split('\n'):
        line = line.rstrip('\r')

        # Skip empty lines and comments
        if not line.strip() or line.strip().startswith(';'):
            continue

        # Split on first '=' only
        if '=' not in line:
            continue

        key, value = line.split('=', 1)
        key = key.strip()
        if strip_values:
            value = value.strip()

        if key:
            # Strip comma-based metadata suffix (e.g., "key,P" → "key")
            # This is used in some source files to track properties
            clean_key = key.split(',')[0].strip()
            if clean_key:
                result[clean_key] = value

    return result


@timed
def load_source_files(
    sources_dict: Dict[str, Dict[str, str]],
    hierarchy: List[str],
    user_overrides: Optional[Dict[str, str]] = None,
    custom_path: Optional[str | Path] = None,
    enhancements_key_categories: Optional[Dict[str, str]] = None,
) -> List[StringEntry]:
    """Load source files and build StringEntry list using hierarchy merge.

    Merges multiple sources in hierarchy order, then creates StringEntry objects.
    The original_value field contains the merged baseline. The custom_value field
    starts empty and will be populated when user edits in the UI.

    Args:
        sources_dict: Dictionary mapping source names to their key-value dicts.
                     e.g., {"global": {...}, "contracts": {...}, "components": {...}}
        hierarchy: Ordered list of source names to merge.
                  e.g., ["global", "contracts", "components"]
        user_overrides: Optional dict of pre-existing user edits to apply with highest priority.
                       Applied after all sources are merged.
        custom_path: DEPRECATED. Kept for backward compatibility. Use user_overrides instead.

    Returns:
        List of StringEntry objects with merged baseline values and user edits applied.
        custom_value will contain pre-existing edits if user_overrides provided.
    """
    entries = []

    # Handle legacy custom_path parameter
    if custom_path and not user_overrides:
        logger.info(f"Loading user overrides from legacy path: {custom_path}")
        user_overrides = parse_ini_file(custom_path, strip_values=False)

    logger.info(f"Starting merge of {sum(len(d) for d in sources_dict.values())} total keys from {len(sources_dict)} sources")
    logger.info(f"Hierarchy: {hierarchy}, Sources available: {list(sources_dict.keys())}")

    # Filter hierarchy to only include sources that exist in sources_dict
    filtered_hierarchy = [s for s in hierarchy if s in sources_dict]
    logger.info(f"Filtered hierarchy: {filtered_hierarchy}")

    # Filter each source to only include relevant keys based on source type
    from src.utils.settings import AppSettings

    filtered_sources = {}
    for source_name in filtered_hierarchy:
        source_data = sources_dict[source_name]

        # User source is special - never filter it (it's app-generated overrides)
        if source_name == AppSettings.SOURCE_USER:
            filtered_sources[source_name] = source_data
            continue

        # Map source types to their relevant categories
        source_category_filters = {
            AppSettings.SOURCE_GLOBAL: None,           # No filtering - load all
            "language": None,                           # No filtering - language overlay
            AppSettings.SOURCE_ENHANCEMENTS: None,      # No filtering
        }

        category_filter = source_category_filters.get(source_name)

        if category_filter:
            # Filter keys to only those matching the category
            filtered_data = {}
            for key, value in source_data.items():
                if StringEntry.extract_category(key) == category_filter:
                    filtered_data[key] = value
            logger.info(f"Filtered {source_name}: {len(source_data)} keys -> {len(filtered_data)} keys (category: {category_filter})")
            filtered_sources[source_name] = filtered_data
        else:
            # No filtering for this source
            filtered_sources[source_name] = source_data

    # Separate user overrides from the base merge so we can correctly populate
    # custom_value and original_value independently.
    # User data comes either from the explicit user_overrides param or sources_dict["user"].
    effective_user_overrides: Dict[str, str] = {}
    if user_overrides:
        effective_user_overrides = dict(user_overrides)
    elif AppSettings.SOURCE_USER in filtered_sources:
        effective_user_overrides = dict(filtered_sources[AppSettings.SOURCE_USER])

    # Build base-only hierarchy / sources (exclude user so original_value is the
    # pre-user-edit baseline, not the already-overridden value).
    base_hierarchy = [s for s in filtered_hierarchy if s != AppSettings.SOURCE_USER]
    base_sources = {k: v for k, v in filtered_sources.items() if k != AppSettings.SOURCE_USER}

    try:
        logger.info("Calling merge_sources_by_hierarchy (base only, no user)...")
        base_merged = merge_sources_by_hierarchy(base_sources, base_hierarchy, None)
        logger.info(f"Base merge complete. Result has {len(base_merged)} keys")
    except Exception as e:
        logger.exception(f"Error during merge: {e}")
        raise

    # Track which base source each key came from (for status of non-user entries)
    logger.info("Tracking source origin for each key...")
    source_origin: Dict[str, str] = {}
    for source_name in base_hierarchy:
        source_data = base_sources[source_name]
        for key in source_data.keys():
            source_origin[key] = source_name
    logger.info(f"Source origin tracking complete. {len(source_origin)} keys tracked")

    # Build the full key universe: all base keys + user-only "New" keys, A to Z.
    # A set's own order is another one at every start, and the rows of a
    # category came in it. Sorted by the key itself first, so keys that differ
    # only in capitals keep one order too.
    all_keys = sorted(sorted(base_merged.keys() | effective_user_overrides.keys()),
                      key=str.lower)

    # Create StringEntry for each key
    logger.info("Creating StringEntry objects...")
    base_source = base_hierarchy[0] if base_hierarchy else 'global'
    entry_count = 0
    for key in all_keys:
        # Skip abbreviated ship name entries (e.g. vehicle_Name*_short, vehicle_name*_short,P)
        if key.lower().startswith("vehicle_name") and "_short" in key:
            continue

        entry_count += 1
        if entry_count % 10000 == 0:
            logger.debug(f"Processing entry {entry_count} of ~{len(all_keys)}...")

        original_value = base_merged.get(key, '')
        custom_value = effective_user_overrides.get(key, '')

        # Determine status
        key_in_base = key in base_merged
        in_global_source = key in base_sources.get(base_source, {})
        if custom_value and key_in_base:
            status = 'Modified'
        else:
            source = source_origin.get(key, base_source)
            status = _determine_status_from_source(
                source, base_source,
                key_in_base=key_in_base,
                in_global_source=in_global_source,
            )

        source = source_origin.get(key, 'user' if key not in base_merged else base_source)

        # Determine category: source-based override first, then key-prefix fallback
        if source == 'contracts':
            category = CATEGORY_MISSIONS
        elif 'journal' in key.lower():
            category = 'Journal'
        elif enhancements_key_categories and key in enhancements_key_categories:
            category = enhancements_key_categories[key]
        else:
            category = StringEntry.extract_category(key)

        entry = StringEntry(
            key=key,
            source_file=source,
            category=category,
            original_value=original_value,
            custom_value=custom_value,
            status=status,
        )
        entries.append(entry)

    logger.info(f"Created {len(entries)} StringEntry objects successfully")
    return entries


def leave_out_switched_off(
    sources_dict: Dict[str, Dict[str, str]],
    user_overrides: Dict[str, str],
    *,
    game_text: bool,
    string_edits: bool,
) -> Dict[str, str]:
    """Take what a Features switch keeps out of the game's file out of
    *sources_dict*, in place, and return those of *user_overrides* that are
    still written.

    The one rule for it, for the merge Apply writes and for Apply Preview.
    Without *game_text* (Localization Enhancements off) the generated text
    goes. Without *string_edits* (String Editor off) the player's own edits
    go, and user.ini keeps them for when it is back on.
    """
    from src.utils.settings import AppSettings

    if not game_text:
        sources_dict.pop(AppSettings.SOURCE_ENHANCEMENTS, None)
    if string_edits:
        return user_overrides
    sources_dict.pop(AppSettings.SOURCE_USER, None)
    return {}


def strip_unwritten_new_keys(
    sources_dict: Dict[str, Dict[str, str]],
    user_overrides: Dict[str, str],
    include_new: bool,
) -> Set[str]:
    """Take the New strings Apply does not write out of *sources_dict*, in
    place, and return the keys of those it does.

    A New string is one the game's own file (the `global` source) lacks. This
    is the one rule for which of them reach the game's file. The merge for
    Apply, the already-applied check and the Config tab's Apply Preview all
    use it, so what is written, compared and counted is the same:

    * A text the user typed is always written. An override equal to the text
      Smart Citizen made is not one: the String Editor leaves it behind when
      an edit is undone, and user.ini does not keep it.
    * A text Smart Citizen made for a key it found in the game's data (a
      discovered item) is written only with *include_new*, the Config tab's
      Include discovered items, and only when there is a text.
    * A key the game's file has with other capitals is left out, and so is a
      second New key that differs only by capitals. The game looks a string
      up whatever its capitals and keeps the first one it loads.

    New is worked out from the sources and not from the table's statuses:
    Simple mode applies straight after a generation, before the reload, so on
    a first run the table knows no discovered item yet. With no `global`
    source nothing can be told to be discovered, so only overrides are left.
    The `global` source itself is never touched.
    """
    from src.utils.settings import AppSettings

    stock = sources_dict.get(AppSettings.SOURCE_GLOBAL) or {}
    made: Dict[str, str] = {}
    for name, source in sources_dict.items():
        if stock and name not in (AppSettings.SOURCE_GLOBAL, AppSettings.SOURCE_USER):
            made.update((key, text) for key, text in source.items() if text and key not in stock)
    typed = {key for key, text in user_overrides.items()
             if text and key not in stock and text != made.get(key)}

    written: Set[str] = set()
    # The user's own texts first, so one of them wins over a made-up text
    # whose key differs only by capitals.
    candidates = sorted(typed) + (sorted(made.keys() - typed) if include_new else [])
    if candidates:
        taken = {key.lower() for key in stock}
        for key in candidates:
            if key.lower() not in taken:
                taken.add(key.lower())
                written.add(key)

    for name, source in sources_dict.items():
        if name != AppSettings.SOURCE_GLOBAL:
            sources_dict[name] = {
                key: text for key, text in source.items() if key in stock or key in written
            }
    return written


def count_enhancement_categories(
    sources_dict: Dict[str, Dict[str, str]],
    enhancements_key_categories: Optional[Dict[str, str]] = None,
) -> Counter:
    """Category breakdown of the enhancements merged into the game file.

    Shared by the Apply success dialog (#399) and the Config tab's Apply
    Preview (#443), so the two cannot report different totals. Both take the
    New strings Apply does not write out of the enhancements source first
    (strip_unwritten_new_keys), then count what is left.

    Counts sources_dict["enhancements"], not the table's entries: Simple mode
    applies before the reload that refreshes the entries, so on a first-time
    generation they have no enhancements yet. Each key's category is the
    generator's own map first, then the key prefix, because the two differ
    (medical consumables are "Medical Consumables" in the map but "Gear" by
    prefix). A key a user has overridden is still counted: it is still in the
    enhancements source.
    """
    from src.utils.settings import AppSettings

    categories = enhancements_key_categories or {}
    return Counter(
        categories.get(key) or StringEntry.extract_category(key)
        for key in sources_dict.get(AppSettings.SOURCE_ENHANCEMENTS, {})
    )


@timed
def load_sources_from_settings(
    unread: Optional[list] = None,
) -> tuple[Dict[str, Dict[str, str]], List[str], Dict[str, str]]:
    """Load all sources from application settings.

    For remote URLs, loads from cached local files if available.
    For local paths, loads directly.
    Remote sources are downloaded asynchronously by the update checker, not here.

    Args:
        unread: When given, a user.ini that is there but could not be read is
            added to it as an ``UnreadUserIni``, and loads no user source, as
            before (#700).

    Returns:
        Tuple of (sources_dict, hierarchy) where:
        - sources_dict: Dict mapping source names to key-value dicts
        - hierarchy: List of source names in merge order
    """
    from src.utils.settings import AppSettings

    sources_dict: Dict[str, Dict[str, str]] = {}
    hierarchy = AppSettings.get_merge_hierarchy()

    # Map source names to their cached file names in Documents cache
    cache_mapping = {
        AppSettings.SOURCE_GLOBAL:      "base.ini",
    }

    cache_dir = AppSettings.get_cache_dir()

    # Load each configured source
    logger.info(f"Loading sources from settings. Available sources: {AppSettings.AVAILABLE_SOURCES}")
    for source_name in AppSettings.AVAILABLE_SOURCES:
        if not AppSettings.is_source_enabled(source_name):
            logger.debug(f"Source {source_name} is disabled")
            continue

        source_path = AppSettings.get_source_path(source_name)
        if not source_path:
            logger.debug(f"Source {source_name} has no path configured")
            continue

        logger.info(f"Processing source {source_name}: {source_path}")

        try:
            # Handle URLs vs local files
            if source_path.startswith('http://') or source_path.startswith('https://'):
                # For remote sources, load from cached local file in AppData (must exist)
                if source_name in cache_mapping:
                    cache_file = cache_dir / cache_mapping[source_name]
                    logger.info(f"Looking for cache file: {cache_file}")

                    if cache_file.exists():
                        logger.info(f"Cache file found, parsing {source_name}...")
                        source_data = parse_ini_file(cache_file)
                        if source_data:
                            sources_dict[source_name] = source_data
                            logger.info(f"Loaded {len(source_data)} entries from {source_name}")
                        else:
                            logger.warning(f"Parsed {source_name} but got empty result")
                    else:
                        logger.error(f"Remote source {source_name} requires download. Cache not found: {cache_file}")
                        raise FileNotFoundError(f"Source {source_name} cache not found. Run auto-update to download: {cache_file}")
                continue

            # Local file path
            logger.info(f"Loading local file {source_path}...")
            local_file = Path(source_path)

            # User source can be empty on first run
            if source_name == AppSettings.SOURCE_USER:
                try:
                    source_data = read_user_ini(local_file)
                except OSError as e:
                    # Not a user.ini with no edits (#700): the caller is told,
                    # so nothing is saved over the edits it could not read.
                    from src.utils.pak_extractor import windows_reason
                    logger.warning(f"Could not read {source_path}: {e}")
                    if unread is not None:
                        unread.append(UnreadUserIni(source_path, windows_reason(e)))
                    continue
                if source_data:
                    sources_dict[source_name] = source_data
                    logger.info(f"Loaded {len(source_data)} entries from {source_name}")
                elif local_file.exists():
                    logger.info(f"User overrides file is empty: {source_path}")
                else:
                    logger.info(f"No user overrides yet: {source_path}")
                continue

            # Other local sources must exist
            if not local_file.exists():
                logger.error(f"Local file not found: {source_path}")
                raise FileNotFoundError(f"Source {source_name} file not found: {source_path}")

            source_data = parse_ini_file(source_path)
            if source_data:
                sources_dict[source_name] = source_data
                logger.info(f"Loaded {len(source_data)} entries from {source_name}")
        except Exception as e:
            logger.exception(f"Failed to load source {source_name} from {source_path}: {e}")

    # ── Language overlay ─────────────────────────────────────────────────────
    # If a non-English language is selected, load its global.ini on top of the
    # English base so keys missing from the translation fall back to English.
    # The language source is inserted just before the user source (or at the
    # end of the base hierarchy if there is no user entry).
    _SOURCE_LANGUAGE = "language"
    selected_language = AppSettings.get_selected_language()
    if selected_language != AppSettings.DEFAULT_LANGUAGE:
        lang_path = AppSettings.get_language_global_ini_path(selected_language)
        if lang_path is not None:
            lang_data = parse_ini_file(lang_path)
            if lang_data:
                sources_dict[_SOURCE_LANGUAGE] = lang_data
                logger.info(
                    f"Loaded {len(lang_data)} entries from language overlay: {selected_language}"
                )
                if AppSettings.SOURCE_USER in hierarchy:
                    idx = hierarchy.index(AppSettings.SOURCE_USER)
                    hierarchy = hierarchy[:idx] + [_SOURCE_LANGUAGE] + hierarchy[idx:]
                else:
                    hierarchy = hierarchy + [_SOURCE_LANGUAGE]
            else:
                logger.warning(
                    f"Language overlay file for '{selected_language}' exists but parsed empty; "
                    f"falling back to English strings"
                )
        else:
            logger.warning(
                f"Language global.ini not found for '{selected_language}'; using English only"
            )

    # ── Enhancements ────────────────────────────────────────────────────────
    # Derived from AppSettings so adding a new enhancement type in ENHANCEMENT_CATEGORY_FILES
    # automatically produces a correct category here — no manual sync required.
    _ENHANCEMENTS_LABEL_CATEGORY = {
        file_label: AppSettings.ENHANCEMENT_LABELS[cat_key]
        for cat_key, file_labels in AppSettings.ENHANCEMENT_CATEGORY_FILES.items()
        for file_label in file_labels
        if cat_key in AppSettings.ENHANCEMENT_LABELS
    }
    enhancements_key_categories: Dict[str, str] = {}
    enabled_categories = AppSettings.get_enabled_enhancement_categories()
    if enabled_categories:
        # Enhancements live next to the active language's base.ini, so a
        # non-English language reads its own (language-prose + English stats)
        # files instead of the English ones bleeding through (#30, Approach 1).
        enhancements_dir = AppSettings.get_enhancements_dir(selected_language)
        enhancements_combined: Dict[str, str] = {}
        for label, filename in AppSettings.ENHANCEMENTS_FILES.items():
            if label not in enabled_categories:
                continue
            enhancements_file = enhancements_dir / filename
            if enhancements_file.exists():
                data = parse_ini_file(enhancements_file)
                category = _ENHANCEMENTS_LABEL_CATEGORY.get(label)
                if category:
                    for key in data:
                        enhancements_key_categories[key] = category
                else:
                    logger.warning(
                        f"Enhancement label {label!r} has no category mapping — "
                        "add it to AppSettings.ENHANCEMENT_CATEGORY_FILES"
                    )
                enhancements_combined.update(data)
                logger.info(f"Loaded {len(data)} enhancement entries from {filename}")
            else:
                logger.debug(f"Enhancements file not found (skipping): {enhancements_file}")

        if enhancements_combined:
            sources_dict[AppSettings.SOURCE_ENHANCEMENTS] = enhancements_combined
            logger.info(f"Enhancements: {len(enhancements_combined)} total entries loaded")
            # Insert "enhancements" just before "user" in the hierarchy (or at end if no user)
            if AppSettings.SOURCE_USER in hierarchy:
                idx = hierarchy.index(AppSettings.SOURCE_USER)
                hierarchy = hierarchy[:idx] + [AppSettings.SOURCE_ENHANCEMENTS] + hierarchy[idx:]
            else:
                hierarchy = hierarchy + [AppSettings.SOURCE_ENHANCEMENTS]

    logger.info(f"load_sources_from_settings complete. Loaded sources: {list(sources_dict.keys())}")
    return sources_dict, hierarchy, enhancements_key_categories


@timed
def load_overrides(target_path: str | Path) -> Dict[str, str]:
    """Load override strings from target_strings.ini.

    Args:
        target_path: Path to target_strings.ini

    Returns:
        Dictionary of overrides
    """
    # strip_values=False: user.ini values round-trip verbatim so a space
    # favourite prefix is not silently stripped away on reload (#100).
    return parse_ini_file(target_path, strip_values=False)


def _determine_status_from_source(
    source_name: str, base_source: str, *,
    key_in_base: bool, in_global_source: bool = True,
) -> str:
    """Determine status based on which source provided the value.

    Args:
        source_name: Name of the source that provided this value
        base_source: Name of the base source (usually 'global')
        key_in_base: Whether the key exists in the merged base (i.e. in
            base.ini or a non-user source). False means the key was
            added by the user and has no base value.
        in_global_source: Whether the key exists in the stock base
            source (e.g. base.ini). False when the key was discovered
            from DataForge XML via the enhancements pipeline and has
            no entry in the global source.

    Returns:
        One of:
        - 'New': key absent from the stock base — either XML-discovered
          via the enhancements pipeline or user-added
        - 'Modified': user explicitly customized this value
        - 'Enhanced': Smart Citizen's enhancements pipeline produced
          this value (ship stats, mission rewards, etc.) without user
          intervention. Distinct from 'Modified' so the user can see
          at a glance what they changed vs. what the app generated.
        - 'Unmodified': from the stock base source (global), unchanged
        - 'Modified' (fallback): some other higher-priority source
          overrode the base — kept generic since this branch is rare
          post-1.0 (the four URL-based sources retired in 0.7.0).
    """
    from src.utils.settings import AppSettings

    if not key_in_base:
        return 'New'  # Not in any base source — user-added
    if not in_global_source:
        return 'New'  # Only in enhancements, not in stock base — XML-discovered
    if source_name == AppSettings.SOURCE_USER:
        return 'Modified'  # User explicitly customized
    if source_name == AppSettings.SOURCE_ENHANCEMENTS:
        return 'Enhanced'  # Generated by Smart Citizen's enhancement pipeline
    if source_name == base_source:
        return 'Unmodified'  # From base, not overridden
    return 'Modified'  # Overridden by higher-priority source


def status_without_override(entry: StringEntry, global_keys) -> str:
    """The status a load gives *entry* when it has no user override (#531).

    For an override cleared in the table: Reset to Original, an emptied
    Custom or Sort Order cell, an emptied editor dock, a removed favourite,
    and a reload that keeps such a clear. Reset to Original, a removed
    favourite and a cleared Sort Order used to label the row Unmodified, and
    an emptied cell or dock Modified, so a cleared enhanced row lost its
    Enhanced and a cleared discovered one its New, which Apply goes by to
    leave discovered items out while Include discovered items is off.
    *global_keys* holds the keys of the stock base source (the `global`
    source's dict). The entry's ``source_file`` names the base source its
    value came from, or the user source for a key only user.ini has.
    """
    from src.utils.settings import AppSettings

    return _determine_status_from_source(
        entry.source_file, AppSettings.SOURCE_GLOBAL,
        key_in_base=entry.source_file != AppSettings.SOURCE_USER,
        in_global_source=entry.key in global_keys,
    )
