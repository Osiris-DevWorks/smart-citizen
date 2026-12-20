"""Read the mining scan signature (e.g. ``7,200``) off a screen capture.

Qt-free: works on the red channel of a capture as raw bytes, so tests can
drive it with fixture images. ``src/gui/sco_overlay.py`` wraps it as the
SCO ``SignatureReader``.

The readout is a short row of ~11 px tall digits (at 1600 px screen
height) with a comma before the last three. Steps:

1. Threshold the red channel. The digits are white-cored, and red keeps
   their shape best through the HUD's colour fringing. Horizontal runs
   wider than a glyph are dropped first, so a bright panel edge touching
   the digits can't merge with them. When no threshold of the red channel
   gives a reading that decodes, the blue channel is tried the same way:
   over snow or a bright sky the orange panel behind the digits is as red
   as the digits, and only its blue is clearly darker. Green comes last,
   for a panel washed so pale that its blue clips too.
2. Find connected blobs, keep digit-sized ones, and chain neighbours that
   share a top and baseline. A blob as tall as a digit but too wide for one
   is two or three digits whose strokes touch (a "4"'s crossbar reaching
   the next digit on a 4K screen, or two 0s bloomed together with HDR), so
   it is cut where the fewest pixels are lit, never closer to its edge than
   a "1" is wide. A comma joined to the foot of a digit, as HDR bloom
   leaves it, is peeled off that digit. A chain only counts if a comma
   sits on its baseline before its last three digits, sized against the
   chain's own digits, which rules out other HUD text. A chain with
   anything right after its last digit is dropped too: the readout stands
   alone, and a cargo size such as "12,000 µSCU" goes on with its unit
   (#592).
3. Match each digit to the nearest reference glyph in
   ``sco_digit_samples.py`` (min-max normalised, coarse grid, correlation).
4. Prefer the reading that decodes to a known deposit. Where a digit's
   runners-up are close, try them too: valid signatures are sparse, so this
   fixes look-alike misses such as 8 read as 0, 6 or 9. A leading zero is
   never a reading. Every threshold of a channel is read and the best
   match kept: a low threshold can blur a 6 into an 8 that decodes too.
   A channel whose readings all decode to nothing does not end the search,
   and its best undecoded reading stands only when no channel decodes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from itertools import product
from typing import Callable, Optional

from src.utils.mining_signatures import decode_signature
from src.utils.sco_digit_samples import DIGIT_SAMPLES

# Digit height in px on a 1600 px tall screen; callers scale it.
DIGIT_HEIGHT_AT_1600 = 11

# Red level that counts as "glyph"; tried in order until one finds a row.
THRESHOLDS = (180, 210, 150)

# Blue level that counts as "glyph", tried in order once no red threshold
# gives a reading that decodes. Over snow or a bright sky the orange panel
# behind the digits is as red as the white digits (both over 230 on
# Microtech), while its blue stays at about 125-180 against the digits'
# 230-255. Blue is the second pass, not the first: on a dark background the
# HUD's fringing moves blue a pixel sideways, and red keeps the shape best.
# 210 comes first because at 180 the faint inside of a 6 or 9 on the panel
# fills in and it reads as 0. 245 is for a panel washed pale over snow with
# HDR, where the panel's blue reaches 230-245 and only the digits clip.
BLUE_THRESHOLDS = (210, 230, 180, 245)

# Green level that counts as "glyph", the last pass. Where the panel glows
# behind the first digits its blue clips to 255 as the digits do, while its
# green stays a little lower. Green is last because the panel's green is
# close to the digits' everywhere else: adding 240 gained no reading and
# made two misreads.
GREEN_THRESHOLDS = (250,)

# Digit heights looked for, against the one the caller expects (a Golem's
# readout at the default field of view). The readout is drawn in the 3D
# cockpit, so a wider field of view draws it smaller: about 0.65 of that at
# max field of view, and the Aurora's readout is as small (#546). Each size
# takes digits from 0.75 to 1.35 of it (``_is_digit_tall``), so together they
# cover about 0.5 to 1.35.
DIGIT_SCALES = (1.0, 0.7)

# Glyphs are compared on this coarse grid. Small on purpose: it absorbs
# per-cockpit font weight and JPEG/fringe noise.
GRID_W, GRID_H = 4, 7

# Runner-up digits within this score of the best are tried as alternatives
# (at most ALT_COUNT per digit). At 0.3 a number no deposit has was swapped
# for one that decodes: with HDR on Microtech 70,000 read 76,000 or 10,000,
# 87,000 read 57,000, and "12.0km" under an UNKNOWN marker read 12,000.
ALT_MARGIN = 0.15
ALT_COUNT = 4

# A glyph narrower than this share of its row's height can only be a 1. On
# the Prospector's Thrust gauge a sliver of the ring beside "000" matched a
# 3 or a 6 at about 0.5, and three sharp zeros lifted the row's mean past
# MIN_READING_SCORE, so the gauge showed as Salvage (#650). Every other digit
# in tests/fixtures/sco is at least 0.38 of its row's height wide, also
# scaled down to 0.6; a 1 can be 0.22.
NARROW_GLYPH = 0.34

# A reading must match its reference glyphs at least this well on average,
# so other white text (desktop clocks and dates while alt-tabbed) stays
# silent. Real readouts score 0.9+ against the live samples.
MIN_READING_SCORE = 0.80

# A reading that decodes to nothing is only reported when every digit
# matches at least this well, so other HUD text ("UNKNOWN") stays silent.
MIN_UNDECODED_SCORE = 0.85

# The readout digits are white, but chromatic fringing shifts green and
# blue a pixel or two sideways, and on a planet the orange panel tints them.
# An inked pixel counts as white when green and blue within FRINGE_PX of it
# reach WHITE_LEVEL of its red. Real readouts have 0.7+ of their inked
# pixels white; red "WARNING" and green/yellow "UNKNOWN" HUD text 0.2 or less.
FRINGE_PX = 2
WHITE_LEVEL = 0.7
MIN_WHITE_FRACTION = 0.45

# A blob is digit-tall from DIGIT_TALL_MIN to DIGIT_TALL_MAX expected digit heights.
DIGIT_TALL_MIN = 0.75
DIGIT_TALL_MAX = 1.35

# A comma is at most this tall and this wide, against the height of the
# digits in its row.
COMMA_MAX_HEIGHT = 0.6
COMMA_MAX_WIDTH = 0.5

# A digit with a comma joined to its foot (``_peel_comma``) can be up to
# this many expected digit heights tall: the comma hangs below the baseline.
COMMA_JOINED_MAX = 1.7

# A digit-tall blob up to this many digit heights wide is taken for touching
# digits and cut apart; each part must be at least MIN_PART_WIDTH of the
# blob's own height wide, as a "1" is. Narrower parts would let the cut land
# in the hollow of a 0: with HDR the clipped white glyphs bloom, two 0s touch
# along a column with more ink than either hollow, and "00" came out as three
# slivers.
MAX_JOINED_WIDTH = 2.6
MIN_PART_WIDTH = 0.3

# A glyph starting within TRAILING_GAP digit heights after a row's last
# digit, on its line and at least TRAILING_MIN_HEIGHT of a digit tall, is
# text that goes on: a unit such as "µSCU" (#592). The mining readout has
# nothing after it.
TRAILING_GAP = 1.0
TRAILING_MIN_HEIGHT = 0.4
TRAILING_DROP = 0.4


@dataclass(frozen=True)
class SignatureReading:
    """Text found in the capture plus its box ``(x, y, w, h)`` in capture px."""
    text: str
    box: tuple[int, int, int, int]
    score: float


# A horizontal run of foreground pixels. The reader runs several times a
# second while the game plays, so both helpers below let the regex engine
# (C) walk the pixels and keep Python to one step per run, not per pixel.
_RUN = re.compile(rb"\x01+")


def _components(width: int, height: int, mask: bytearray) -> list[tuple[int, int, int, int]]:
    """Bounding boxes ``(x, y, w, h)`` of 8-connected foreground blobs.

    8-connected so a thin stroke that only touches diagonally (the planet
    HUD's "3") stays one glyph. Works on runs: a run joins every run in the
    row above that overlaps it or touches it at a corner.
    """
    parent: list[int] = []
    bbox: list[list[int]] = []    # per run, [x0, y0, x1, y1], merged into roots

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    above: list[tuple[int, int, int]] = []    # (x0, x1, run id), x1 inclusive
    for y in range(height):
        row = y * width
        current = []
        k, n_above = 0, len(above)
        for m in _RUN.finditer(mask, row, row + width):
            x0, x1 = m.start() - row, m.end() - row - 1
            rid = len(parent)
            parent.append(rid)
            box = [x0, y, x1, y]
            bbox.append(box)
            # Skip runs above that end left of this one's reach; they can't
            # touch this run or any later one in the row.
            while k < n_above and above[k][1] < x0 - 1:
                k += 1
            j, root = k, rid
            while j < n_above and above[j][0] <= x1 + 1:
                a = find(above[j][2])
                if a != root:
                    # The run's set joins the run above's set.
                    parent[root] = a
                    ba = bbox[a]
                    if box[0] < ba[0]:
                        ba[0] = box[0]
                    if box[1] < ba[1]:
                        ba[1] = box[1]
                    if box[2] > ba[2]:
                        ba[2] = box[2]
                    if box[3] > ba[3]:
                        ba[3] = box[3]
                    root, box = a, ba
                j += 1
            current.append((x0, x1, rid))
        above = current
    return [(b[0], b[1], b[2] - b[0] + 1, b[3] - b[1] + 1)
            for i, b in enumerate(bbox) if parent[i] == i]


def _mask(width: int, height: int, red: bytes, threshold: int, max_run: int) -> bytearray:
    table = bytes(1 if v >= threshold else 0 for v in range(256))
    mask = bytearray(red.translate(table))
    # Drop wide horizontal runs (panel edges, bright horizons).
    wide = re.compile(rb"\x01{%d,}" % (max_run + 1))
    spans = [m.span() for row in range(0, width * height, width)
             for m in wide.finditer(mask, row, row + width)]
    for start, end in spans:
        mask[start:end] = bytes(end - start)
    return mask


def _is_digit_tall(box, digit_px) -> bool:
    return DIGIT_TALL_MIN * digit_px <= box[3] <= DIGIT_TALL_MAX * digit_px


def _is_comma_sized(box, digit_height) -> bool:
    """At most COMMA_MAX_HEIGHT and COMMA_MAX_WIDTH of *digit_height*."""
    return box[3] <= COMMA_MAX_HEIGHT * digit_height and box[2] <= COMMA_MAX_WIDTH * digit_height


def _split_joined(width, mask, box, digit_px) -> list[tuple[int, int, int, int]]:
    """Cut a blob too wide for one digit into digit-wide parts.

    Cuts at the column with the fewest lit pixels (that column is the bridge
    and belongs to neither part), nearest the middle on a tie, and again in
    a part still too wide. Each part's box is trimmed to its own pixels.
    Returns ``[box]`` for a blob narrow enough already, and nothing for one
    too wide to be touching digits.
    """
    x0, y0, w, h = box
    if w <= digit_px:
        return [box]
    min_part = max(2, round(MIN_PART_WIDTH * h))
    if w > MAX_JOINED_WIDTH * digit_px or w < 2 * min_part + 1:
        return []
    ink = [sum(mask[y * width + x] for y in range(y0, y0 + h)) for x in range(x0, x0 + w)]
    cut = min(range(min_part, w - min_part), key=lambda i: (ink[i], abs(2 * i + 1 - w)))
    parts = []
    for start, end in ((x0, x0 + cut), (x0 + cut + 1, x0 + w)):
        rows = [y for y in range(y0, y0 + h)
                if any(mask[y * width + x] for x in range(start, end))]
        if rows:
            part = (start, rows[0], end - start, rows[-1] - rows[0] + 1)
            parts.extend(_split_joined(width, mask, part, digit_px))
    return parts


def _trimmed(width, mask, x0, x1, y0, y1):
    """The box of the lit pixels in columns x0..x1-1, rows y0..y1-1, or None."""
    rows = [y for y in range(y0, y1) if any(mask[y * width + x] for x in range(x0, x1))]
    return (x0, rows[0], x1 - x0, rows[-1] - rows[0] + 1) if rows else None


def _peel_comma(width, mask, box):
    """Split a comma off the digit it touches: ``(digit box, comma box)``.

    With HDR the clipped white glyphs bloom, and the comma's foot joins the
    next digit's bottom-left corner (or the previous one's bottom-right).
    Columns at the blob's left or right edge whose ink all lies in its lower
    half, and reaches its bottom row below the rest of the blob, are that
    comma: every digit has ink in the top half of its outer columns (the
    "1"'s flag, the bars of "5" and "7", the curves of the rest), and the
    one low edge a digit has, the foot of a "1" in some cockpits, ends on
    the baseline. Returns ``(box, None)`` when there is none.
    """
    x0, y0, w, h = box
    mid, bottom = y0 + h / 2, y0 + h - 1
    for columns in (range(x0, x0 + w), range(x0 + w - 1, x0 - 1, -1)):
        peeled = []
        for x in columns:
            lit = [y for y in range(y0, y0 + h) if mask[y * width + x]]
            if not lit or lit[0] < mid:
                break
            peeled.append((x, lit))
        if (not peeled or len(peeled) > COMMA_MAX_WIDTH * h or len(peeled) == w
                or not any(lit[-1] == bottom for _, lit in peeled)):
            continue
        xs = [x for x, _ in peeled]
        cx0, cx1 = min(xs), max(xs) + 1
        comma = _trimmed(width, mask, cx0, cx1, y0, y0 + h)
        digit = (_trimmed(width, mask, cx1, x0 + w, y0, y0 + h) if cx0 == x0
                 else _trimmed(width, mask, x0, cx0, y0, y0 + h))
        # A comma hangs below the digits' baseline; a "1"'s foot does not.
        if digit is not None and comma[1] + comma[3] > digit[1] + digit[3]:
            return digit, comma
    return box, None


def _candidate_rows(width, height, mask, digit_px, boxes=None):
    """Digit chains shaped like ``N,NNN`` or ``NN,NNN``: (boxes, top, base).

    *boxes* are the mask's blobs, when the caller has them already.
    """
    if boxes is None:
        boxes = _components(width, height, mask)
    # Sized against the tallest digit taken here; each row checks its commas
    # against its own digits below.
    commas = [b for b in boxes if _is_comma_sized(b, DIGIT_TALL_MAX * digit_px)]
    digits = []
    for b in boxes:
        # A digit with a comma joined to its foot is taller than a digit.
        if not DIGIT_TALL_MIN * digit_px <= b[3] <= COMMA_JOINED_MAX * digit_px:
            continue
        # Too tall, or wider than a digit (half its height), may be a comma
        # joined to a digit.
        if not _is_digit_tall(b, digit_px) or b[2] > 0.5 * b[3]:
            b, comma = _peel_comma(width, mask, b)
            if comma is not None:
                commas.append(comma)
        if _is_digit_tall(b, digit_px):
            digits.extend(part for part in _split_joined(width, mask, b, digit_px)
                          if _is_digit_tall(part, digit_px))
    digits.sort()
    rows = []
    used = set()
    for i, first in enumerate(digits):
        if i in used:
            continue
        chain = [first]
        used.add(i)
        for j in range(i + 1, len(digits)):
            if j in used:
                continue
            nxt, last = digits[j], chain[-1]
            gap = nxt[0] - (last[0] + last[2])
            if gap > 1.6 * digit_px:
                if nxt[0] > last[0] + 3 * digit_px:
                    break
                continue
            if (gap >= -1 and abs(nxt[1] - last[1]) <= 2
                    and abs(nxt[1] + nxt[3] - last[1] - last[3]) <= 2):
                chain.append(nxt)
                used.add(j)
        if len(chain) < 4:
            continue
        bottoms = sorted(b[1] + b[3] for b in chain)
        base = bottoms[len(bottoms) // 2]
        top = min(b[1] for b in chain)
        # The comma is sized against these digits, not the expected height:
        # with HDR the white glyphs bloom, and 12 px digits carry a 6 px comma.
        tall = base - top
        for k in range(len(chain) - 1):
            left, right = chain[k], chain[k + 1]
            has_comma = any(
                left[0] + left[2] - 1 <= c[0] and c[0] + c[2] <= right[0] + 1
                and base - 2 <= c[1] + c[3] <= base + 0.5 * tall
                and c[1] >= top + 0.5 * tall
                and _is_comma_sized(c, tall)
                for c in commas
            )
            if has_comma and 1 <= k + 1 <= 2 and len(chain) - (k + 1) >= 3:
                row = chain[:k + 4]
                # The readout stands alone. Text after its last digit is a
                # unit: a cargo size such as "12,000 µSCU" (#592).
                if len(chain) == len(row) and not _has_trailing_text(row, top, base, boxes):
                    rows.append((row, top, base))
                break
    return rows


def _has_trailing_text(row, top, base, boxes) -> bool:
    """True when a glyph sits right after the row's last digit on its line.

    Catches the "µ" of "µSCU", which is too short to chain as a digit. The
    glyph must be glyph-sized and on the line (a µ's tail reaches below it,
    by less than ``TRAILING_DROP``), so a bright patch of sky or snow
    beside the readout does not hide it.
    """
    tall = base - top
    right = max(b[0] + b[2] for b in row)
    return any(
        right - 1 <= b[0] <= right + TRAILING_GAP * tall
        and TRAILING_MIN_HEIGHT * tall <= b[3] <= DIGIT_TALL_MAX * tall
        and top - TRAILING_DROP * tall <= b[1] < base
        and top + 0.5 * tall < b[1] + b[3] <= base + TRAILING_DROP * tall
        for b in boxes
    )


def _rows_at_each_size(width, height, red, threshold, digit_px):
    """Candidate rows at one threshold for each of ``DIGIT_SCALES``.

    The mask and its blobs are worked out once and shared by every size.
    Runs wider than the largest digit are dropped from the mask.
    """
    mask = _mask(width, height, red, threshold, int(1.2 * digit_px * max(DIGIT_SCALES)))
    boxes = _components(width, height, mask)
    for scale in DIGIT_SCALES:
        yield from _candidate_rows(width, height, mask, digit_px * scale, boxes)


def _features(pixels: list[list[int]]) -> list[float]:
    """Area-sample a glyph onto the grid, min-max normalise, unit vector."""
    h, w = len(pixels), len(pixels[0])
    lo = min(min(r) for r in pixels)
    hi = max(max(r) for r in pixels)
    out = []
    for gy in range(GRID_H):
        y0, y1 = gy * h / GRID_H, (gy + 1) * h / GRID_H
        for gx in range(GRID_W):
            x0, x1 = gx * w / GRID_W, (gx + 1) * w / GRID_W
            total = area = 0.0
            for y in range(int(y0), min(h, int(y1 + 0.999))):
                wy = min(y + 1, y1) - max(y, y0)
                for x in range(int(x0), min(w, int(x1 + 0.999))):
                    wx = min(x + 1, x1) - max(x, x0)
                    total += wy * wx * pixels[y][x]
                    area += wy * wx
            out.append((total / area - lo) / (hi - lo + 1e-9))
    mean = sum(out) / len(out)
    centred = [v - mean for v in out]
    norm = sum(v * v for v in centred) ** 0.5 or 1.0
    return [v / norm for v in centred]


@lru_cache(maxsize=1)
def _references() -> tuple[tuple[str, tuple[float, ...]], ...]:
    refs = []
    for digit, w, h, hexdata, _source in DIGIT_SAMPLES:
        raw = bytes.fromhex(hexdata)
        pixels = [list(raw[y * w:(y + 1) * w]) for y in range(h)]
        refs.append((digit, tuple(_features(pixels))))
    return tuple(refs)


def _rank_digit(pixels: list[list[int]]) -> list[tuple[float, str]]:
    """Best correlation per digit, highest first."""
    feat = _features(pixels)
    best: dict[str, float] = {}
    for digit, ref in _references():
        score = sum(a * b for a, b in zip(feat, ref))
        if score > best.get(digit, -2.0):
            best[digit] = score
    return sorted(((s, d) for d, s in best.items()), reverse=True)


def _glyph_pixels(width, red, box, top, base, threshold):
    """Red pixels of one digit, trimmed to its inked columns within the row."""
    x0, _, w, _ = box
    cols = [x for x in range(x0, x0 + w)
            if any(red[y * width + x] >= threshold for y in range(top, base))]
    if not cols:
        return None
    return [[red[y * width + x] for x in range(cols[0], cols[-1] + 1)]
            for y in range(top, base)]


def _read_row(width, red, row, threshold) -> Optional[SignatureReading]:
    boxes, top, base = row
    ranked = []
    for box in boxes:
        pixels = _glyph_pixels(width, red, box, top, base, threshold)
        if pixels is None:
            return None
        ranked.append(_rank_digit(pixels))
    # Each digit's best guess, plus runners-up when they're close; a narrow
    # glyph is a 1 or no digit.
    options = [[r[0]] + [alt for alt in r[1:ALT_COUNT] if r[0][0] - alt[0] <= ALT_MARGIN]
               if box[2] >= NARROW_GLYPH * (base - top) else [s for s in r if s[1] == "1"]
               for box, r in zip(boxes, ranked)]
    best_any = best_decoded = None
    for combo in product(*options):
        if combo[0][1] == "0":
            continue
        text = "".join(d for _, d in combo)
        score = sum(s for s, _ in combo) / len(combo)
        if best_any is None or score > best_any[0]:
            best_any = (score, text, min(s for s, _ in combo))
        if decode_signature(int(text)) and (best_decoded is None or score > best_decoded[0]):
            best_decoded = (score, text)
    if best_decoded is not None and best_decoded[0] >= MIN_READING_SCORE:
        score, text = best_decoded
    elif best_any is not None and best_any[2] >= MIN_UNDECODED_SCORE:
        score, text, _ = best_any
    else:
        return None
    x0 = boxes[0][0]
    x1 = max(b[0] + b[2] for b in boxes)
    split = len(text) - 3
    return SignatureReading(f"{text[:split]},{text[split:]}", (x0, top, x1 - x0, base - top),
                            score)


def _is_white(width, red, green, blue, row, threshold) -> bool:
    """True when most of the row's inked pixels have green and blue nearby."""
    boxes, top, base = row
    x0 = boxes[0][0]
    x1 = max(b[0] + b[2] for b in boxes)
    inked = white = 0
    for y in range(top, base):
        line = y * width
        for x in range(x0, x1):
            r = red[line + x]
            if r < threshold:
                continue
            inked += 1
            lo, hi = line + max(0, x - FRINGE_PX), line + min(width, x + FRINGE_PX + 1)
            need = WHITE_LEVEL * r
            if max(green[lo:hi]) >= need and max(blue[lo:hi]) >= need:
                white += 1
    return inked > 0 and white >= MIN_WHITE_FRACTION * inked


def _passes(red, green, blue):
    """The ``(channel, thresholds)`` to read, in the order they are tried:
    red at ``THRESHOLDS``, then, with *green* and *blue*, blue at
    ``BLUE_THRESHOLDS`` and green at ``GREEN_THRESHOLDS``."""
    yield red, THRESHOLDS
    if green is not None and blue is not None:
        yield blue, BLUE_THRESHOLDS
        yield green, GREEN_THRESHOLDS


def cut_glyphs(width: int, height: int, red: bytes, digit_count: int,
               digit_px: float = DIGIT_HEIGHT_AT_1600,
               green: Optional[bytes] = None,
               blue: Optional[bytes] = None) -> Optional[list[tuple[int, int, bytes]]]:
    """Cut a readout's digits out as reference glyphs for ``DIGIT_SAMPLES``.

    Finds the first row with *digit_count* digits, the way
    :func:`read_signature` would, and returns each digit's ``(width,
    height, pixels)`` without matching it, so a crop the reader got
    wrong can still teach it. The pixels are from the channel the row was
    found in (red, or blue on a bright planet). None when
    no such row is found.
    """
    if len(red) != width * height or width <= 0 or height <= 0:
        return None
    colour = green is not None and blue is not None
    if colour and not len(green) == len(blue) == len(red):
        return None
    for channel, thresholds in _passes(red, green, blue):
        for threshold in thresholds:
            for row in _rows_at_each_size(width, height, channel, threshold, digit_px):
                boxes, top, base = row
                if len(boxes) != digit_count:
                    continue
                if colour and not _is_white(width, channel, green, blue, row, threshold):
                    continue
                glyphs = [_glyph_pixels(width, channel, box, top, base, threshold)
                          for box in boxes]
                if all(glyphs):
                    return [(len(px[0]), len(px), bytes(v for line in px for v in line))
                            for px in glyphs]
    return None


def read_signature(width: int, height: int, red: bytes,
                   digit_px: float = DIGIT_HEIGHT_AT_1600,
                   green: Optional[bytes] = None,
                   blue: Optional[bytes] = None,
                   should_stop: Callable[[], bool] = lambda: False) -> Optional[SignatureReading]:
    """Find and read the signature in a ``width`` x ``height`` red channel.

    *digit_px* is the expected digit height in capture pixels; digits down
    to about half of it are found too (``DIGIT_SCALES``). With the
    *green* and *blue* channels too, coloured text (red warnings, green
    markers) is skipped, and the blue channel is tried after red
    (``_passes``). Returns the best reading, preferring one that decodes, or None.
    *should_stop* is asked before each threshold and ends the read with None.
    """
    if len(red) != width * height or width <= 0 or height <= 0:
        return None
    colour = green is not None and blue is not None
    if colour and not len(green) == len(blue) == len(red):
        return None
    undecoded = None
    for channel, thresholds in _passes(red, green, blue):
        # Every threshold of the channel is read and the best match kept: a
        # low threshold can blur a 6 into an 8 that decodes too, while a
        # higher one reads it sharp.
        decoded = []
        for threshold in thresholds:
            if should_stop():
                return None
            rows = [row for row in _rows_at_each_size(width, height, channel, threshold, digit_px)
                    if not colour or _is_white(width, channel, green, blue, row, threshold)]
            readings = [r for row in rows if (r := _read_row(width, channel, row, threshold))]
            decoded += [r for r in readings
                        if decode_signature(int(r.text.replace(",", "")))]
            # A later threshold may keep a thin stroke whole and read a number
            # that decodes; this one's best stands only if none does.
            if readings and undecoded is None:
                undecoded = max(readings, key=lambda r: r.score)
        if decoded:
            return max(decoded, key=lambda r: r.score)
    return undecoded
