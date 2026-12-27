"""Owned-blueprint tagging (#157).

Users mark blueprint items they already own; an ``[Owned]`` tag is then woven
onto that item wherever it appears in a mission reward POTENTIAL BLUEPRINTS
list. Keyed by item *display name* (issue #157 option a) because the GUI table
never sees item UUIDs — it works purely from localization keys and values.

Qt-free and settings-free so it can be unit-tested with plain strings: the
Tag Builder's enclosing style is per-category, user-configurable, live
QSettings state, so it's never read here directly. Callers who need
non-default-enclosing matching (#352) resolve the user's live Tag Builder
config themselves (see ``enclosings_from_tag_configs`` below, which is the
one place this module references ``tag_builder``'s plain data tables — not
settings) and hand this module a plain ``enclosings`` tuple. The transform is
idempotent: it strips any existing ``[Owned]`` tags before re-applying, so it
can run on every load and on every toggle without doubling.

Values use a literal ``\\n`` (backslash-n) line separator — the in-INI encoding
the parser and game both read — so all matching here is on the two-character
sequence, not a real newline.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from functools import lru_cache
from typing import Collection, Iterable, Mapping, Sequence

# The bullet line separator inside a stored INI value (literal backslash-n).
_NL = "\\n"
# A POTENTIAL BLUEPRINTS bullet: "\n- <name>". Names can carry a leading
# component tag ("[Mil-S1-A] Norfield") and we keep everything up to the next
# separator.
_BULLET_RE = re.compile(re.escape(_NL) + r"- ([^\\]+)")
# The owned tag we weave in. EM4 renders blue in-game — the visibility the
# request asked for ("so it's in blue").
_OWNED_TAG = " <EM4>[Owned]</EM4>"
# Strip a previously-applied owned tag (with or without the leading space).
_OWNED_STRIP_RE = re.compile(r"\s*<EM4>\[Owned\]</EM4>")
# Default (open, close) pairs to strip when a caller doesn't pass its own —
# today's original hardcoded Square-only behavior, preserved exactly so every
# existing caller that doesn't know about #352 is unaffected.
_DEFAULT_ENCLOSINGS: tuple[tuple[str, str], ...] = (("[", "]"),)
# The Tag Builder's "None (space only)" style, which renders no delimiter at
# all. It travels in an ``enclosings`` tuple like any other configured pair;
# _build_tag_patterns has nothing to build from it and skips it, while
# normalize_item_name reads its presence as "the space-only heuristic is worth
# running here". Not in _DEFAULT_ENCLOSINGS, so a caller that hasn't resolved
# the user's real config never pays for a style nobody asked for.
NONE_STYLE_ENCLOSING: tuple[str, str] = ("", "")


def strip_via_stock_diff(tagged: str, stock: str) -> "str | None":
    """Recover the tag text by diffing *tagged* against *stock* -- the
    item's known pre-Tag-Builder value for the same loc key -- rather than
    guessing the tag/name boundary from *tagged* alone (#352). Authoritative,
    not a heuristic: works for every enclosing style, including "None (space
    only)", since it never has to examine the tag's own shape -- it only
    needs to know what ISN'T the name.

    Returns the leftover tag text (possibly ``""`` if *tagged* already equals
    *stock*, i.e. not actually tagged), or ``None`` if *stock* isn't a prefix
    or suffix of *tagged* (nothing to recover -- caller falls back to
    bracket/heuristic stripping). Both sides are NFKC-folded and
    whitespace-trimmed before comparing, matching normalize_item_name's own
    folding, so a stray non-breaking space can't defeat the match.

    Only usable where a caller actually knows the item's stock value for the
    same key (build_blueprint_metadata's Pass 1, the Owned-star column) --
    mission bullet text, the hardcoded MANUAL_BLUEPRINT_ITEMS names, SCMDB
    imports, and Game.log-scanned names have no associated key, so they fall
    back to :func:`_looks_like_none_style_tag_word` instead.
    """
    stock_n = unicodedata.normalize("NFKC", stock or "").strip()
    if not stock_n:
        return None
    tagged_n = unicodedata.normalize("NFKC", tagged or "")
    if tagged_n.strip() == stock_n:
        return ""
    if tagged_n.endswith(stock_n):
        return tagged_n[: -len(stock_n)].strip()
    if tagged_n.startswith(stock_n):
        return tagged_n[len(stock_n):].strip()
    return None


# Conservative "does this look like a None-enclosing tag word" fallback for
# contexts with no stock value to diff against (mission bullets, manual
# items, SCMDB imports, Game.log names -- see strip_via_stock_diff's
# docstring). Deliberately narrow: an earlier, looser version (any
# multi-letter word not shaped like a size token) misfired on ordinary
# multi-word real names -- "10-Series Greatsword Cannon" has a real,
# hyphenated leading word ("10-Series") that a loose bare-digit size check
# would misclassify as a tag. Requiring BOTH an embedded Tag-Builder
# separator char (hyphen/underscore/dot/slash/pipe -- i.e. the tag's
# elements are actually joined together, not just an ordinary word) AND a
# strict "S"-prefixed size token or lone A-F grade letter inside it closes
# that hole: "10-Series" has a separator but no "S<digits>"/lone-letter
# sub-token, so it's correctly left alone, while "MIL-S1-A"/"E-S2" still
# match. Still probabilistic -- it can miss a real tag (space-separated
# elements, e.g. "Military S2 A", have no separator char to key off) or, in
# principle, mis-strip an unlucky real name shaped exactly like a tag one
# never occurred in testing but can't be ruled out entirely. Accepted
# trade-off for contexts where the fully-reliable diff isn't available.
_NONE_STYLE_SEPARATOR_CHARS = frozenset("-_./|")
_NONE_STYLE_SIZE_RE = re.compile(r"^S\d{1,2}$", re.IGNORECASE)
_NONE_STYLE_GRADE_RE = re.compile(r"^[A-F]$", re.IGNORECASE)
# Every bracket char any ENCLOSINGS style renders with. A word wrapped in one
# of these (e.g. "[Mil-S1-A]" when the caller's configured `enclosings` is
# Round only, not Square) belongs to the bracket-based stripping logic, not
# this heuristic -- without this guard, a bracketed tag from a style that's
# simply not in the currently-active set would get incorrectly swept up here
# instead of being left alone as intended.
_BRACKET_CHARS = frozenset("[](){}<>")


def _looks_like_none_style_tag_word(word: str) -> bool:
    if not word or not any(ch in word for ch in _NONE_STYLE_SEPARATOR_CHARS):
        return False
    if word[0] in _BRACKET_CHARS or word[-1] in _BRACKET_CHARS:
        return False
    toks = [t for t in re.split(r"[^A-Za-z0-9]+", word) if t]
    return any(_NONE_STYLE_SIZE_RE.match(t) or _NONE_STYLE_GRADE_RE.match(t) for t in toks)


def find_none_style_tag_word(s: str) -> "tuple[str, str] | None":
    """Find a leading or trailing "None (space only)" tag-shaped word in *s*.

    Returns ``(tag_word, remainder)`` if found, else ``None``. Shared by
    :func:`strip_none_style_tag_heuristic` (owned_items' own callers only
    want the remainder, i.e. the bare name) and blueprint_meta.
    parse_component_tag (wants the tag word itself, to classify class/size/
    grade out of it) so both stay in sync with one matching rule -- see
    :func:`_looks_like_none_style_tag_word` for that rule and its known
    limitations.
    """
    parts = s.split(" ", 1)
    if len(parts) == 2 and _looks_like_none_style_tag_word(parts[0]):
        return parts[0], parts[1]
    parts = s.rsplit(" ", 1)
    if len(parts) == 2 and _looks_like_none_style_tag_word(parts[1]):
        return parts[1], parts[0]
    return None


def strip_none_style_tag_heuristic(s: str) -> str:
    """Best-effort leading/trailing tag-word strip for "None" enclosing when
    no stock value is available to diff against -- see
    :func:`find_none_style_tag_word`."""
    found = find_none_style_tag_word(s)
    return found[1] if found else s


_SIZE_ALONE_RE = re.compile(r"(?:Size |S)?\d+", re.IGNORECASE)

# Collapse any run of whitespace to a single space. Runs after NFKC folds a
# non-breaking space (U+00A0, seen in log names like "Lynx\xa0Legs") into a
# plain space, so the same item from a log and from loc data normalize alike.
_WS_RE = re.compile(r"\s+")

# CIG's own POTENTIAL BLUEPRINTS bullet text appends a category annotation to
# some items -- "Bendix (Fuel Nozzle)", "Arbor MH1 Mining Laser (Mining
# Laser)", "5CA 'Akura' (Shield)", "Trawler Scraper Module (Salvage Mod)" --
# that never appears on the item's own item_Name value. Left unstripped, the
# bullet-extracted name never matches the real (tagged) item, so it shows up
# as a separate, untagged "Other"-type entry in the Blueprint Tracker instead
# of joining with the real one (confirmed via tests/fixtures/kraken_global_
# latest.ini across at least these 8 categories -- almost certainly a
# systemic gap, not specific to any one item type). A small explicit
# allow-list rather than "strip any trailing (...)": some items carry a
# parenthetical that IS part of their real distinguishing name (e.g. "Artimex
# Arms (Modified)"), and blindly stripping those would collide two actually
# different items into one.
_BULLET_CATEGORY_ANNOTATIONS = frozenset({
    "Cooler", "Fuel Nozzle", "Mining Laser", "Powerplant", "Quantum Drive",
    "Radar", "Salvage Mod", "Shield",
})
_TRAILING_CATEGORY_RE = re.compile(
    r"\s*\((" + "|".join(re.escape(w) for w in _BULLET_CATEGORY_ANNOTATIONS) + r")\)\s*$"
)

# Known one-off mismatches between a mission bullet's name and the item's real
# localized display name that AREN'T explained by a key-slug or filename
# fallback -- the mission author simply wrote a short/informal name, or the
# generator deliberately strips a leading CIG size prefix from blueprint-list
# output (_strip_cig_size_prefix in generate_enhancements_ini.py) so the list
# reads with one size convention.
#
# Applied inside normalize_item_name, so BOTH sides of every comparison fold
# to the real name. That symmetry is the point: this table used to live in
# blueprint_meta.py, where it resolved bullets for the Blueprint Tracker's
# item list only. The owned-set matching in apply_owned_to_value never saw it,
# so a mission bullet reading "Hofstede" was compared against an owned entry
# stored as "S00 Hofstede" and never matched -- the item showed as owned in
# the tracker but its bullet never got an [Owned] tag in game (#346).
#
# Keys are what a bullet says; values are the item's real display name.
# Extend for any other reported mismatch that isn't a key-slug case.
BULLET_NAME_ALIASES: dict[str, str] = {
    "Arbor": "S0 Arbor",
    "Helix": "S0 Helix",
    "Hofstede": "S00 Hofstede",
    "Klein": "Lawson Mining Laser",
    # Fuel nozzles (#266 follow-up): most manufacturer variants resolve
    # generically via the key-slug fallback (their real key follows
    # Nozzle_FuelGiver_<MFR>_Nozzle<Variant>_Name), but these three still
    # showed up ungarbled/untagged after that fix -- their real underlying
    # key must not match that exact pattern.
    "Nozzle Fuelgiver Grin Nozzlefast": "Norfield",
    "Nozzle Fuelgiver Grin Nozzleverysecure": "Harkin",
    "Nozzle Fuelgiver Misc Nozzlestandard": "RN-7s",
}

# Marks the start of a blueprint-bearing section. The header text is
# user-configurable (AppSettings.MISSION_HEADER_DEFAULTS["blueprints"]) but the
# default is BP_SECTION_HEADER; we match that default case-insensitively. This
# module stays settings-free by design, so it owns the default literal rather
# than importing AppSettings, and the settings default is kept in sync with it.
# blueprint_meta.py and entry_filter.py import BP_SECTION_HEADER from here so
# the three matchers share one source of truth. A value with no such header has
# no bullets to tag, so it passes through untouched.
#
# CIG uses a SECOND, entirely different header for missions that offer more
# than one blueprint pool (confirmed via tests/fixtures/kraken_global_
# latest.ini: "MULTIPLE BLUEPRINT POOLS" appears on 35 missions in the
# fixture, vs. 237 using "POTENTIAL BLUEPRINTS" -- e.g. the mining-laser
# purchase-order contracts that award a weapon/armor Pool 1 alongside a
# mining-laser/radar Pool 2). Missions using this header were entirely
# unscanned before this fix -- not just untagged, absent from the Blueprint
# Tracker altogether, regardless of any per-item fix.
_ALT_BP_SECTION_HEADER = "MULTIPLE BLUEPRINT POOLS"
BP_SECTION_HEADER = "POTENTIAL BLUEPRINTS"


@lru_cache(maxsize=16)
def _build_tag_patterns(enclosings: tuple[tuple[str, str], ...]):
    """Compiled (leading_re, trailing_re) for the given (open, close) pairs.

    Matches a Tag Builder tag on either side of a name -- "[Mil-S1-A] Norfield"
    (prepend) or "Norfield [Mil-S1-A]" (append), since the category's
    placement setting can put it on either side (#352). ``enclosings`` must be
    a tuple of 2-tuples (hashable, so this cache works) -- a plain caller-built
    list will raise from deep inside lru_cache, a confusing place to debug, so
    callers should always hand over a tuple. Returns (None, None) when no pair
    has both a non-empty open and close (e.g. an empty tuple, or the "None
    (space only)" style, which has no delimiter and so can never be reversed
    by a regex -- a permanent limitation, not a bug to fix later).
    """
    alts = "|".join(
        re.escape(o) + r"[^" + re.escape(c) + r"]*" + re.escape(c)
        for o, c in enclosings if o and c
    )
    if not alts:
        return None, None
    return (
        re.compile(r"^(?:" + alts + r")\s*"),
        re.compile(r"\s*(?:" + alts + r")$"),
    )


def enclosings_from_tag_configs(
    tag_configs: dict,
    categories: tuple[str, ...] = ("components", "missiles", "ship_weapons", "armor"),
) -> tuple[tuple[str, str], ...]:
    """Reduce a ``{category: TagConfig}`` dict (from ``AppSettings.get_all_tag_
    configs()``) to the deduplicated set of (open, close) enclosing pairs
    actually in play, for callers who need to match a tag back off a name.

    Only the categories that tag the name of an item a blueprint can make
    are considered by default (armor since #492: armor pieces are
    blueprint rewards too, so a Round-bracketed armor tag on an item name or
    a mission bullet must still strip back to the bare name) --
    ``commodities`` tags non-ownable trade goods and ``mission_titles`` tags
    mission title text via a separate mechanism (see
    blueprint_meta._TITLE_TAG_RE); neither is relevant to Blueprint Tracker
    matching.

    Armor counts only while its tag is on (it is off by default). It never
    uses the "None (space only)" style: the Armor tab does not offer it,
    because the space-only heuristic could not strip a one-word armor tag such
    as "H" (tag_builder.NO_NONE_ENCLOSING_CATEGORIES), and a stored "none"
    reads as Square. The guard below drops such a pair anyway, so it can
    never switch that heuristic's mis-strip risk on for everybody.

    Square is always included, regardless of what's actually configured:
    enhancements.ini is a generated artifact that may still carry
    yesterday's Square-tagged values if the user hasn't regenerated since
    changing a setting, and Square never collides with a real Star Citizen
    item name (unlike Round/Curly/Angle, which sometimes do) -- so keeping it
    costs nothing and closes that transition-window gap.
    """
    from src.utils.tag_builder import _ENCLOSING_BY_KEY, tag_enabled

    pairs = {("[", "]")}
    for cat in categories:
        cfg = tag_configs.get(cat)
        if cfg is None:
            continue
        o, c = _ENCLOSING_BY_KEY.get(cfg.enclosing, ("[", "]"))
        if cat == "armor" and (not tag_enabled(cfg) or not (o and c)):
            continue
        # The "None (space only)" style is ("", "") -- a real configured
        # enclosing with no delimiter, so it's reported like any other rather
        # than dropped. _build_tag_patterns skips it (there's nothing to build
        # a regex from) and normalize_item_name reads its presence as
        # permission to run the space-only heuristic. Dropping it here is what
        # made that heuristic unconditional: with no way to tell whether any
        # category actually uses None, it had to run for everybody, so every
        # user carried its mis-strip risk while only None users could benefit.
        pairs.add((o, c))
    return tuple(sorted(pairs))


@lru_cache(maxsize=8)
def _build_bp_header_re(custom_header: "str | None"):
    """Compiled header-matching regex, optionally widened to ALSO recognize
    *custom_header* -- the user's actual configured "blueprints" mission
    header (AppSettings.get_mission_headers()["blueprints"]), which the
    generator writes verbatim into mission text instead of the hardcoded
    default when the user has renamed it (#353). Without this, has_bp_section
    /_bp_section_span never matched a renamed header at all, so the Blueprint
    Tracker silently stopped scanning every mission -- not just mis-tagging
    one, the whole feature going dark for anyone who renamed this header.

    Anchored to an ``<EM3>``/``<EM4>`` wrapper (matching open/close tag
    number, like _SECTION_HEADER_RE below), not a bare substring search: the
    generator always writes the header as ``f"<{em}>{header}</{em}>"``
    (generate_enhancements_ini.py), so requiring that wrapper here too rules
    out an unrelated, coincidental occurrence of the header text elsewhere in
    the SAME mission's own prose. This matters far more once the header is
    user-renameable -- "POTENTIAL BLUEPRINTS" is distinctive enough to never
    collide with real flavor text by accident, but a user-chosen replacement
    (a real report: renamed to "stuff") can easily be an ordinary word CIG's
    own mission dialogue already uses elsewhere in the same body, which the
    old bare-substring match would treat as the section start and sweep every
    stray "\\n- <word>" prose bullet between that false match and the real
    header (or next section) into the item set as if they were blueprints.

    *custom_header* is skipped (falls back to the module-level default-only
    pattern) when empty or already equal to one of the built-in headers, so
    the common "never renamed it" case doesn't pay for an extra regex build.
    Cached because this can be called once per entry across a full rescan.
    """
    parts = [BP_SECTION_HEADER, _ALT_BP_SECTION_HEADER]
    if custom_header:
        custom_header = custom_header.strip()
        if custom_header and custom_header.upper() not in {p.upper() for p in parts}:
            parts.append(custom_header)
    alt = "|".join(re.escape(p) for p in parts)
    # A trailing parenthesised qualifier is part of the header, not a
    # different header. CIG ships several: "Potential Blueprints (Repeat
    # Only)", "(BitZeros Only)", "(Nyx Only)", "(Pyro IV/V Area Only)", and
    # "Multiple Blueprint Pools (Yormandi Eye Only)" -- 20 lines across the
    # 292 header-bearing lines in tests/fixtures/kraken_global_latest.ini.
    # Requiring the wrapper to hold *only* the header text dropped every one
    # of them, which is the same "mission silently absent from the tracker"
    # failure this function exists to fix, just for a different subset. The
    # group stays optional and bounded to one parenthesised run, so it still
    # rejects unrelated text: "<EM3>stuffed animals</EM3>" does not match a
    # header renamed to "stuff".
    return re.compile(
        r"<EM([34])>\s*(?:" + alt + r")(?:\s*\([^)]*\))?\s*</EM\1>",
        re.IGNORECASE,
    )


def has_bp_section(value: str, bp_header: "str | None" = None) -> bool:
    """True if *value* contains a recognised blueprint-section header.

    Single source of truth for the "is this a blueprint-bearing mission
    body" gate used by blueprint_meta.py (before collecting a Desc for
    bullet scanning) and entry_filter.py (the String Editor's "BP
    Descriptions" checkbox) -- both used to do their own raw ``BP_SECTION_
    HEADER in value.upper()`` substring check, which missed the
    "MULTIPLE BLUEPRINT POOLS" header entirely.

    ``bp_header``, when given, is the user's actual configured "blueprints"
    mission header (#353) -- see :func:`_build_bp_header_re`. Defaults to
    matching only the built-in headers when omitted, matching this
    function's original hardcoded behavior exactly.
    """
    return bool(_build_bp_header_re(bp_header).search(value or ""))


# A tag that MIGHT be a genuine section header (POTENTIAL BLUEPRINTS, ITEM
# REWARDS, MISSION DETAILS, BLUEPRINT DATA, ...) — filtered further in
# _bp_section_span against the known non-header sub-header shapes: region
# labels (<EM4>[Nyx]</EM4>), reputation-tier labels (<EM4>Awarded from
# Contractor level variants</EM4>), and blueprint-pool labels (<EM4>Pool
# 1</EM4>, <EM4>Pool 2</EM4> -- appear under a MULTIPLE BLUEPRINT POOLS
# header, grouping that mission's several independent bullet lists).
_SECTION_HEADER_RE = re.compile(r"<EM([34])>([^<]*)</EM\1>")
# Reputation-tiered contracts (Adagio Industrial salvage, Bounty Hunters
# Guild, Security, ...) group their blueprint bullets under one of these
# per-tier sub-headers *inside* the section — e.g. "Awarded from Contractor
# level variants" followed by that tier's bullet list, sometimes repeated
# for multiple tiers in one mission body. None of these are section
# boundaries; treating them as one silently truncated the span before any
# bullets were ever reached, so items awarded this way (Scraper Modules —
# Trawler/Cinch/Abrade — among others) never surfaced in the Blueprint
# Tracker at all, tag or no tag.
_AWARDED_FROM_RE = re.compile(r"^awarded from .+ variants$", re.IGNORECASE)
# "Pool 1", "Pool 2", ... under a MULTIPLE BLUEPRINT POOLS header.
_POOL_LABEL_RE = re.compile(r"^pool \d+$", re.IGNORECASE)


def _bp_section_span(value: str, bp_header: "str | None" = None):
    """Return (start, end) spanning just the blueprint section's bullet
    content — from right after its header (POTENTIAL BLUEPRINTS or MULTIPLE
    BLUEPRINT POOLS, or the user's renamed header -- see :func:`has_bp_
    section`) up to the next real section header (or end of string). ``None``
    when there's no such section.

    Bounding the scan this way matters: CIG mission bodies sometimes carry a
    stray "\\n- <word>" line in the flavor-text prose *before* the header
    (e.g. "\\n- Stows\\n"), and a body with both a blueprint section and a
    later ITEM REWARDS section (e.g. "\\n- Council Scrip") puts a real
    bullet-shaped line after it too. Un-scoped bullet matching swept both
    into the blueprint item set. Bullets across ALL pools/tiers within one
    section are pooled into a single set -- this module doesn't track which
    specific pool/tier a bullet belongs to, matching the pre-existing
    region-label behaviour.

    The END boundary doesn't need ``bp_header`` awareness even if the user
    also renamed "MISSION DETAILS"/"ITEM REWARDS"/etc: the loop below treats
    ANY other ``<EM3>``/``<EM4>`` tag as the next section's start regardless
    of its specific text, so a renamed header there is already handled.
    """
    m = _build_bp_header_re(bp_header).search(value)
    if not m:
        return None
    start = m.end()
    end = len(value)
    for hm in _SECTION_HEADER_RE.finditer(value, start):
        text = hm.group(2).strip()
        if text.startswith("[") or _AWARDED_FROM_RE.match(text) or _POOL_LABEL_RE.match(text):
            continue
        end = hm.start()
        break
    return start, end


def written_text(text: str) -> str:
    """*text* as two writings of a name are compared: Unicode folded, one space
    for any run of them, and no ``[Owned]`` tag."""
    return _WS_RE.sub(" ", _OWNED_STRIP_RE.sub("", unicodedata.normalize("NFKC", text))).strip()


def _is_tag_after_name(inner: str) -> bool:
    """Whether what brackets at the end of a name hold is a tag and not the
    name's own ("(15 cap)", "(Modified)", "(S1)"): a tag of the Tag Builder's,
    but never a size alone, which no item is tagged with, or one with a word of
    the player's own that has a size or a grade in it."""
    from src.utils.tag_builder import is_name_tag

    return (_looks_like_none_style_tag_word(inner)
            or (is_name_tag(inner, bracketed=True) and not _SIZE_ALONE_RE.fullmatch(inner)))


def normalize_item_name(
    name: str,
    enclosings: "Sequence[tuple[str, str]] | None" = None,
    stock: "str | None" = None,
    written: "Mapping[str, str] | None" = None,
) -> str:
    """Reduce a bullet/name to a stable identity for matching.

    Applies, in order: NFKC unicode folding (so a non-breaking space becomes a
    plain space), removal of any ``[Owned]`` tag, removal of a leading *and* a
    trailing Tag Builder tag (``[Mil-S1-A] Norfield`` and ``Norfield
    [Mil-S1-A]`` both reduce to the bare name), removal of a trailing
    bullet-only category annotation (``Bendix (Fuel Nozzle)`` -> ``Bendix``),
    whitespace collapse, and finally a BULLET_NAME_ALIASES lookup that folds a
    known short bullet name onto the item's real display name (``Hofstede``
    -> ``S00 Hofstede``). Used for both the owned set and bullet matching, so
    a tagged bullet, a log-imported name, and a bare item row all resolve to
    one key.

    ``stock``, when given, is the item's known pre-Tag-Builder value for the
    same loc key (#352) -- e.g. ``main_window.py``'s ``self.default_values``,
    the un-enhanced English ``base.ini`` value. When present, it takes
    priority over every other strip below via :func:`strip_via_stock_diff`:
    diffing against a known value is authoritative (works for every enclosing
    style, including "None (space only)", which has no delimiter char to
    guess by) rather than a guess. Only pass this when the caller actually
    has key context (build_blueprint_metadata's Pass 1, the Owned-star
    column) -- bare strings with no associated key (mission bullets, manual
    items, SCMDB imports, Game.log names) have nothing to diff against and
    fall through to the enclosing/heuristic strips below.

    ``enclosings`` is the set of (open, close) delimiter pairs to try
    stripping, e.g. ``(("[", "]"), ("(", ")"))``. Defaults to Square only
    (``[ ]``) when omitted, matching this function's original hardcoded
    behavior exactly -- every caller that hasn't been taught about the Tag
    Builder's configurable enclosing style is unaffected. This module stays
    Qt-free/settings-free: it never reads the user's live Tag Builder config
    itself. A caller that needs the real, currently-configured style resolves
    it via ``enclosings_from_tag_configs(AppSettings.get_all_tag_configs())``
    and passes the result down.

    ``written`` is how every loaded item's name is written now, each with the
    name itself (``build_blueprint_metadata``'s ``written_names``). A mission's
    bullet, a line of the log and an exported list say a name as the item does,
    so a text in there is that item, whatever it looks like, and so is one of
    those names beside a tag (``_name_beside_tag``): a mission can call an item
    by a shorter name (BULLET_NAME_ALIASES). What follows is a guess, for a
    text that is no loaded item's: the English names on a translated load.

    A name has one tag, before it or after it. What Round, Curly or Angle
    brackets hold at its end is only taken off when it reads as a tag
    (``_is_tag_after_name``): 326 of game 5.0's names end in brackets of their
    own, and with Round set "A03 Sniper Rifle Magazine (15 cap)" lost them.

    When neither ``stock`` nor a bracket match resolves anything, a
    conservative fallback (:func:`_looks_like_none_style_tag_word`) tries to
    strip a "None (space only)"-shaped leading/trailing word -- best-effort,
    since there's no delimiter and no known value to confirm it against.

    The alias fold runs last, after the tag/annotation strips, so a decorated
    bullet (``[Mining Laser-S0] Hofstede``) reduces to the bare name first and
    then resolves like any other.

    Both sides of every comparison pass through here (the owned-set entries and
    the mission bullets in ``apply_owned_to_value``), so the folding is
    symmetric and can never introduce a one-sided mismatch. The category-
    annotation strip is safe on both sides even though it's bullet-specific:
    the allow-listed words never appear as a real item_Name's own trailing
    parenthetical, so it's a no-op wherever it doesn't apply.
    """
    if not name:
        return ""
    if written:
        text = written_text(name)
        known = written.get(text) or _name_beside_tag(text, written)
        if known:
            return known
    s = unicodedata.normalize("NFKC", name)
    s = _OWNED_STRIP_RE.sub("", s)
    if stock:
        diff = strip_via_stock_diff(s, stock)
        if diff is not None:
            stock_s = unicodedata.normalize("NFKC", stock).strip()
            stock_s = _WS_RE.sub(" ", stock_s).strip()
            return BULLET_NAME_ALIASES.get(stock_s, stock_s)
    resolved = tuple(enclosings) if enclosings is not None else _DEFAULT_ENCLOSINGS
    leading_re, trailing_re = _build_tag_patterns(resolved)
    if leading_re is not None:
        bare = leading_re.sub("", s)
        after = trailing_re.search(bare)
        tag = after.group().strip() if after else ""
        if tag.startswith("[") or (tag and bare == s and _is_tag_after_name(tag[1:-1])):
            bare = bare[:after.start()]
        s = bare
    # The "None (space only)" heuristic runs only when a category is actually
    # configured that way -- enclosings_from_tag_configs reports that style as
    # the delimiter-less ("", "") pair. It used to run unconditionally, which
    # meant every user paid its risk for a feature only None users could use:
    # it strips a leading/trailing word containing a separator char plus an
    # "S<digits>" or lone A-F token, and real item names can take that shape
    # ("F-4 Blaster" reduces to "Blaster"). No such name is known in today's
    # data -- the real hyphenated names all carry 2-3 letter prefixes (FR-66,
    # NDB-26 Repeater, RN-7s) and are safe -- but CIG adds items constantly,
    # and two names colliding on one key is a wrong [Owned] tag on an item the
    # user does not own. Gating keeps that exposure with the setting that
    # needs it.
    if NONE_STYLE_ENCLOSING in resolved:
        s = strip_none_style_tag_heuristic(s)
    s = _TRAILING_CATEGORY_RE.sub("", s)
    s = _WS_RE.sub(" ", s).strip()
    return BULLET_NAME_ALIASES.get(s, s)


# Characters that can sit between a foreign tool's tag and the real item name.
# A recovered name must start right after one of these (or fill the whole
# string), so a known item can never be matched mid-word: "Colossus" must not
# resolve out of a hypothetical "MegaColossus". Covers every separator seen in
# the wild (space, StarStrings' "/", generic "-_)}>") plus "." and ":" for a
# tool that hasn't been seen yet but uses either as its tag/name divider.
_FOREIGN_TAG_BOUNDARY = frozenset(" ]/-_)}>.:")


# A tag in brackets after a name. Square ones are off it already
# (normalize_item_name), whatever style is picked now.
_TAG_AFTER_RE = re.compile(r"(?P<name>.+?) ?(?:\(([^()]+)\)|\{([^{}]+)\}|<([^<>]+)>)")
# A tag before a name in quotes: ExoAE's second pack writes IND-1B "Colossus".
_QUOTED_NAME_RE = re.compile(r'(?P<tag>[^"]+) "(?P<name>.+)"')


def _name_beside_tag(n: str, catalogue: "Collection[str]") -> "str | None":
    """The real item in *n* when the rest of it is an item tag that hides it
    from ``resolve_against_catalogue``'s suffix: one after the name, or before
    a name in quotes (#766), or before the shorter name a mission uses.

    Smart Citizen writes such names itself, with a tag placed after the name,
    and a log keeps the style of its day: once another is picked, only Square
    brackets came off. ExoAE's ScCompLangPack writes "Colossus Industrial B".
    The rest has to read as a whole tag (``tag_builder.is_name_tag``), so
    "ADP Arms (Modified)" is never taken for "ADP Arms".
    """
    from src.utils.tag_builder import is_name_tag

    def real(name: str) -> "str | None":
        name = BULLET_NAME_ALIASES.get(name.strip(), name.strip())
        return name if name in catalogue else None

    after = _TAG_AFTER_RE.fullmatch(n)
    if after and is_name_tag(after[after.lastindex], bracketed=True):
        found = real(after["name"])
        if found:
            return found
    quoted = _QUOTED_NAME_RE.fullmatch(n)
    if quoted and is_name_tag(quoted["tag"], bracketed=False):
        found = real(quoted["name"])
        if found:
            return found
    words = n.split(" ")
    for count in reversed(range(len(words))):       # the longest name first, as for a suffix
        found = real(" ".join(words[:count]))
        if found and is_name_tag(" ".join(words[count:]), bracketed=False):
            return found
        # Before it a tag needs a separator: "C8R Pisces Flight Blade" has none.
        found, tag = real(" ".join(words[-count:])), " ".join(words[:-count])
        if found and not tag.isalnum() and is_name_tag(tag, bracketed=False):
            return found
    return None


def resolve_against_catalogue(
    name: str, catalogue: "set[str]"
) -> "str | None":
    """Recover the real item a foreign-formatted *name* refers to, or None.

    Star Citizen writes whatever name it was DISPLAYING into Game.log, so a
    player who previously ran another localization editor has that tool's
    naming permanently baked into their old logs. Smart Citizen then scans
    those logs and stores names it can never match against its own item list.
    Reported in #372: a user who had run StarStrings had owned entries reading
    ``Ind/1/B Colossus`` while every other side of the app called the same item
    ``Colossus``, so their blueprints never showed as owned. Deleting and
    regenerating did not help, because the bad names are in the LOGS, not in
    anything Smart Citizen writes.

    Deliberately not a pattern-match against any particular tool's format.
    Matching ``Ind/1/B`` would fix StarStrings and nothing else, and would need
    extending for every editor anyone has ever used. Instead this anchors on
    the one thing we know is true: *catalogue* is the set of real, normalized
    item names built from the current localization data. If a scanned name ends
    in a known real item name, on a word boundary, that is what it refers to,
    whatever decoration precedes it. That works for any tool, including ones
    that do not exist yet.

    Suffix rather than prefix because these tools prepend their tag and leave
    the real name at the end -- StarStrings does, and so does Smart Citizen's
    own default placement. A tag after the name is the exception, and there
    what follows the name must be one (#766, ``_name_beside_tag``): with a
    prefix alone, every "Monolith Backpack Shadowflux" would be a "Monolith
    Backpack". It is asked first, being the stricter of the two.

    Returns None when nothing in *catalogue* is a matching suffix. The longest
    match wins when more than one catalogue entry qualifies, so
    ``Mil/1/B Fierell Cascade`` resolves to ``Fierell Cascade`` and not to the
    equally-real but shorter ``Cascade`` -- two catalogue entries can never
    tie at the same length, since a fixed-length trailing slice of *n* has
    exactly one possible value, so at most one member of a set can equal it.

    Callers pass names that already failed a direct catalogue lookup, so this
    only ever runs on strings that are otherwise unusable. *catalogue* should
    be every real item name this install currently knows about (see
    ``blueprint_meta.known_item_names``), not a narrower "eligible right now"
    subset -- a name absent from *catalogue* only because it means "not a
    known real item", never "known but temporarily unlisted", or a real
    owned item can resolve into an unrelated shorter one and be lost. See
    ``repair_foreign_owned_names``'s docstring for the incident this caused.
    """
    n = normalize_item_name(name)
    if not n:
        return None
    beside = _name_beside_tag(n, catalogue)
    if beside is not None:
        return beside
    best: "str | None" = None
    best_len = -1
    for known in catalogue:
        if not known or len(known) > len(n) or len(known) <= best_len:
            continue
        if not n.endswith(known):
            continue
        if len(n) != len(known) and n[-len(known) - 1] not in _FOREIGN_TAG_BOUNDARY:
            continue
        best, best_len = known, len(known)
    return best


def repair_foreign_owned_names(
    owned: "set[str]", catalogue: "set[str]"
) -> "tuple[set[str], dict[str, str | None]]":
    """Recover/clean *owned* names left by another editor (#372) against
    *catalogue*, returning ``(repaired, renamed)``.

    Pure Qt-free/settings-free core of ``MainWindow._repair_foreign_owned_
    names`` -- that method only owns the ``AppSettings`` read/write and the
    one-shot-on-load timing; this owns the actual decision logic so it is
    directly testable without Qt or a live settings backend.

    ``renamed`` maps every *owned* entry that changed to what it became:
    the recovered real name, or ``None`` when the entry was dropped outright
    because the same real item was already separately present in *owned*
    (a foreign-formatted duplicate of an already-correct entry). An empty
    ``renamed`` means *owned* was already clean and the caller should skip
    writing anything back.

    ``catalogue`` MUST be every real item name currently known -- see
    ``blueprint_meta.known_item_names`` -- not the narrower Blueprint
    Tracker "eligible right now" set (``build_blueprint_metadata``'s keys).
    That narrower set only contains names with an active mission reward or a
    fixed manual entry, so any real item CIG has rotated out of every
    mission's reward pool this patch -- an expected, recurring state, not a
    rare one -- would read as "unmatched" against it. ``resolve_against_
    catalogue`` would then be free to fold that unmatched-but-real name into
    an unrelated shorter owned item's name and this function would discard it
    as a "duplicate", permanently deleting a real ownership record with
    nothing to show for it -- the exact class of silent data loss #372 itself
    was filed over, reintroduced by this repair step under a different
    trigger. Using the wider catalogue means a name is only ever "unmatched"
    when it genuinely isn't a real item this install knows about, which is
    the only case recovery should touch.
    """
    if not catalogue:
        return set(owned), {}
    unmatched = owned - catalogue
    if not unmatched:
        return set(owned), {}
    repaired = set(owned)
    renamed: "dict[str, str | None]" = {}
    for nm in sorted(unmatched):
        real = resolve_against_catalogue(nm, catalogue)
        if real is None:
            continue
        repaired.discard(nm)
        if real in repaired:
            renamed[nm] = None
        else:
            repaired.add(real)
            renamed[nm] = real
    return repaired, renamed


def drop_short_labels(
    owned: "set[str]",
    short_labels: "set[str]",
    other_languages: "Iterable[Mapping[str, Collection[str]]] | None" = (),
) -> "tuple[set[str], set[str]]":
    """Split *owned* into ``(kept, dropped)``, dropping the names in
    *short_labels* (#570), but not one that another cached language uses
    as an item's own name (#569, *other_languages* as
    ``rename_across_languages`` takes them): that is the item, saved while
    that language was loaded, and the rename after this gives it the name
    the Blueprint Tracker lists for it, or else its loaded name (#638).
    Community translations keep some short labels untranslated, so a
    label's text can be another language's item name: the Spanish file
    names the S-38 "S-38 Pistola" and keeps its short label as "S-38
    Pistol", the pistol's English name, which a Spanish load used to drop
    from an Owned set seeded in English. *other_languages* is None when a
    language's file could not be read this time, which leaves that unknown:
    nothing is dropped then, and the next load tries again.

    Before #570 the catalogue this module's repair searched held items' short
    labels (an armour set's name on its own), so a scan, an import or the
    load-time repair could save an old logged name as a short label, which
    matches no blueprint. *short_labels* is ``MainWindow._short_label_names``:
    the labels ``blueprint_meta.item_name_sets`` gives, which leave out a
    label that is also some item's own name, less the names the Blueprint
    Tracker offers, so only those saved labels go. This is the one case where the repair drops
    a name it cannot match: the label is no item at all, and the name the
    logs held cannot be told from it, since one label stands for every piece
    of a set. A scan with Rescan all logs reads those names again.
    """
    if other_languages is None:
        return set(owned), set()
    dropped = owned & short_labels
    if dropped:
        tables = list(other_languages)
        dropped = {nm for nm in dropped if not any(nm in table for table in tables)}
    return owned - dropped, dropped


def rename_across_languages(
    owned: "set[str]",
    catalogue: "set[str]",
    other_languages: "Iterable[Mapping[str, Collection[str]]]",
    names_by_key: "Mapping[str, str]",
    tracker: "Collection[str]" = (),
) -> "tuple[set[str], dict[str, str]]":
    """Rename each name in *owned* to the name the Blueprint Tracker lists
    for its item, or else to its name in the loaded strings, through its loc
    key (#569, #638). Returns ``(renamed_owned, renamed)``.

    The Owned set holds display names, in the language that was loaded when
    each was added, so after a language switch an item owned under its old
    name stayed in Owned under that name and showed again in Available under
    its new one. *other_languages* holds, per other cached language, its
    item names mapped to their loc keys (``blueprint_meta.item_keys_by_name``),
    and *names_by_key* maps each loc key to its name in the loaded strings
    (``blueprint_meta.item_name_sets``).

    *tracker* is the names the Blueprint Tracker lists
    (``build_blueprint_metadata``'s keys). They are not all in one language:
    mission rewards keep their English names on every language, since the
    generator names POTENTIAL BLUEPRINTS bullets from the English file, while
    the starter blueprints (#416) take the loaded language's name. So the
    tracker's own name for an item wins over its loaded name (#638: a French
    load renamed an imported "A03 Sniper Rifle", which the tracker lists, to
    "Fusil sniper A03", which it does not, and skipped it):

    * a name the tracker lists is never renamed;
    * any other name takes the one name all its keys lead to, in the loaded
      strings or any other language: a key leads to the tracker's name when
      the tracker lists its item, and otherwise to its loaded name. So a name
      the loaded strings know can take the tracker's name (a French log's
      "Fusil sniper A03"), and a name they do not know still follows the
      language when no mission offers its item right now, as before #638.

    A name whose keys lead to more than one name stays as it is: a name two
    items share in some language, even when the tracker lists only one of
    them (the name says nothing about which one the user owns), and one no
    language knows. A renamed name that is already in the set is merged into
    it, which is how #564's two S-38 Pistol entries become one.

    ``renamed`` maps every name that changed to the name it became; an
    empty one means nothing changed and the caller writes nothing.
    *other_languages* is read only when some name may need it.
    """
    tracker = set(tracker)
    if not names_by_key or (not catalogue and not tracker):
        return set(owned), {}
    candidates = owned - tracker
    if tracker:
        loaded_keys: "dict[str, set[str]]" = {}
        for key, nm in names_by_key.items():
            loaded_keys.setdefault(nm, set()).add(key)
    else:
        candidates -= catalogue
    if not candidates:
        return set(owned), {}
    tables = list(other_languages)

    def keys_of(nm: str) -> "set[str]":
        keys = set(loaded_keys.get(nm, ())) if tracker else set()
        for table in tables:
            keys.update(table.get(nm, ()))
        return keys

    tracker_by_key: "dict[str, set[str]]" = {}
    for t in tracker:
        for key in keys_of(t):
            tracker_by_key.setdefault(key, set()).add(t)

    def leads_to(key: str) -> "set[str]":
        """The tracker's names for *key*'s item, or else its loaded name, or
        nothing when the loaded strings lack the item."""
        listed = tracker_by_key.get(key)
        if listed:
            return listed
        return {names_by_key[key]} if key in names_by_key else set()

    result = set(owned)
    renamed: "dict[str, str]" = {}
    for nm in sorted(candidates):
        targets: "set[str]" = set()
        for key in keys_of(nm):
            targets |= leads_to(key)
        if len(targets) != 1:
            continue
        (new,) = targets
        if new == nm:
            continue
        result.discard(nm)
        result.add(new)
        renamed[nm] = new
    return result, renamed


def extract_bp_item_names(
    value: str,
    enclosings: "Sequence[tuple[str, str]] | None" = None,
    bp_header: "str | None" = None,
    written: "Mapping[str, str] | None" = None,
) -> set[str]:
    """Return the normalized item names in *value*'s POTENTIAL BLUEPRINTS list.

    Empty when the value has no such section. Scoped to just that section's
    span (see :func:`_bp_section_span`) so a stray prose bullet before the
    header or a real bullet in a later section (ITEM REWARDS, ...) isn't
    picked up as a blueprint item. ``enclosings`` and ``written`` are
    forwarded to :func:`normalize_item_name` and ``bp_header`` to
    :func:`_bp_section_span` -- see their docstrings (#352, #353).
    """
    if not value:
        return set()
    span = _bp_section_span(value, bp_header)
    if span is None:
        return set()
    start, end = span
    # Normalize once per bullet, not twice. The set comprehension used to call
    # normalize_item_name in both the value and the condition; that was cheap
    # when it was two regex subs, but it now walks up to four bracket
    # alternatives, an lru_cache lookup and (when configured) the space-only
    # heuristic, on every bullet of every mission in a full rescan.
    names = (normalize_item_name(m.group(1), enclosings, written=written)
             for m in _BULLET_RE.finditer(value, start, end))
    return {n for n in names if n}


def apply_owned_to_value(
    value: str,
    owned: set[str],
    enclosings: "Sequence[tuple[str, str]] | None" = None,
    bp_header: "str | None" = None,
    written: "Mapping[str, str] | None" = None,
) -> str:
    """Return *value* with ``[Owned]`` on bullets whose item is in *owned*.

    Idempotent: any existing ``[Owned]`` tag is removed first, so the result is
    a pure function of (value, owned) and re-running never doubles the tag.
    Values without a POTENTIAL BLUEPRINTS section are returned unchanged (after
    stripping stale owned tags, in case an item was just un-owned). Retagging
    is scoped to just that section's span (see :func:`_bp_section_span`) so a
    stray prose bullet before the header or a bullet in a later section can
    never be mistaken for a blueprint item. ``enclosings`` and ``written`` are
    forwarded to :func:`normalize_item_name` and ``bp_header`` to
    :func:`_bp_section_span` -- see their docstrings (#352, #353).
    """
    if not value:
        return value
    # Strip any prior owned tags first (handles un-owning + idempotency).
    value = _OWNED_STRIP_RE.sub("", value)
    if not owned:
        return value
    span = _bp_section_span(value, bp_header)
    if span is None:
        return value
    start, end = span

    def _retag(m: re.Match) -> str:
        raw = m.group(1)
        if normalize_item_name(raw, enclosings, written=written) in owned:
            return f"{_NL}- {raw}{_OWNED_TAG}"
        return m.group(0)

    return value[:start] + _BULLET_RE.sub(_retag, value[start:end]) + value[end:]


# The title tag for a mission whose every blueprint is owned. It takes the
# place of the generator's [BP] / [BP?] tag, in the same EM4.
BP_COMPLETE_EM = "<EM4>[BP Complete]</EM4>"
# How it is added to a title with no [BP] tag (the BP Tag switch off).
BP_COMPLETE_TAG = " " + BP_COMPLETE_EM
_BP_COMPLETE_TEXT = "[BP Complete]"
# Strip a tag that stands alone (with its leading space).
_BP_COMPLETE_STRIP_RE = re.compile(r"\s*<EM4>\[BP Complete\]</EM4>")
# The generator's blueprint title tag, which the complete tag replaces.
BP_TITLE_TAG = "<EM4>[BP]</EM4>"
_BP_TITLE_TAG_RE = re.compile(r"<EM4>\[BP\??\]</EM4>")


def tags_fingerprint(names: Iterable[str]) -> str:
    """*names*, the blueprints whose [Owned] tag shows in a mission's list, as
    one short text: the same names give the same one in any order. Kept with
    the game file they were written to (``AppSettings.set_tags_in_game``)."""
    return hashlib.sha256("\n".join(sorted(names)).encode("utf-8")).hexdigest()


def complete_mission_titles(
    title_descs: "Mapping[str, Iterable[str]]",
    names_by_desc: "Mapping[str, Collection[str]]",
    owned: Collection[str],
) -> frozenset:
    """Title keys of the missions whose every blueprint is owned.

    *title_descs* is the generator's ``{title key: desc keys}`` record
    (``blueprint_meta.read_mission_blueprint_descs``); *names_by_desc* is
    ``{desc key: item names}`` from ``build_blueprint_metadata``, the names
    the Blueprint Tracker and the Owned set use. A mission's blueprints are
    the bullets of every description under its title. One whose
    descriptions list no blueprint in the loaded strings (the POTENTIAL
    BLUEPRINTS body field hidden, or descriptions overridden without the
    list) is never complete: nothing says what it awards.
    """
    if not owned:
        return frozenset()
    complete = set()
    for title, descs in title_descs.items():
        names: set = set()
        for desc in descs:
            names.update(names_by_desc.get(desc, ()))
        if names and names.issubset(owned):
            complete.add(title)
    return frozenset(complete)


def apply_bp_complete_to_title(value: str, complete: bool, replaced: str = BP_TITLE_TAG) -> str:
    """Return the title *value* with ``[BP Complete]`` when *complete*, and
    without it otherwise.

    The tag takes the place of the generator's ``[BP]`` / ``[BP?]`` tag, so
    the title reads ``[BP Complete]`` alone, ahead of the reputation tag. A
    title with neither gets it at the end.

    Idempotent, as :func:`apply_owned_to_value` is: an existing tag is
    undone first, so an item moved back to Available puts the old tag back.
    *replaced* is the tag that one stands in for: what
    :func:`bp_title_tag` read before it was added, or "" when it was added
    at the end. The table remembers it per title
    (``MainWindow._bp_tags_under_complete``); Apply merges fresh strings, so
    only a user's override can carry the tag there, and the default
    ``[BP]`` is put back. A title that also still has a ``[BP]`` tag (as
    an earlier version wrote it, next to the tag) just loses the tag.
    """
    if not value:
        return value
    if _BP_COMPLETE_TEXT in value:
        if replaced and not _BP_TITLE_TAG_RE.search(value):
            value = value.replace(BP_COMPLETE_EM, replaced, 1)
        value = _BP_COMPLETE_STRIP_RE.sub("", value)
    if not complete:
        return value
    m = _BP_TITLE_TAG_RE.search(value)
    if m is None:
        return value + BP_COMPLETE_TAG
    return value[:m.start()] + BP_COMPLETE_EM + value[m.end():]


def bp_title_tag(value: str) -> str:
    """The generator's ``[BP]`` / ``[BP?]`` tag in *value*, or ""."""
    m = _BP_TITLE_TAG_RE.search(value or "")
    return m.group(0) if m else ""


def has_bp_complete_tag(value: str) -> bool:
    """True when *value* carries the ``[BP Complete]`` tag (cheap test
    callers use to skip values that need no strip)."""
    return bool(value) and _BP_COMPLETE_TEXT in value
