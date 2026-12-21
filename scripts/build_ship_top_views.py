"""Make the ship top views the overlay's Ship tab draws inside its shield ring.

Reads Battlestations' ship renders (courtesy of Starjump Fleetviewer, credited
on the Legal tab) and writes one small WebP a ship into ``assets/ship_tops/``,
named by the vehicle class name the game's telemetry sends, lower case
(``drak_cutlass_black.webp``). Each picture is trimmed to the ship, turned nose
up (the renders point left), brightened, since the hulls are dark grey on the
dark drawer, and shrunk to fit ``SIZE`` pixels.

    python scripts/build_ship_top_views.py <battlestations checkout> [--out DIR]

Run it again when Battlestations adds ships. Needs Pillow (requirements-dev).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageEnhance

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "assets" / "ship_tops"
SIZE = 256                  # the longest side, about the ring's size on a 4K screen
BRIGHTEN = 1.7              # the renders' hulls are dark grey
WEBP_QUALITY = 85


def ship_renders(checkout: Path) -> dict[str, Path]:
    """Each vehicle class name (lower case) and its top view, from the
    ship files that name one and have a render beside them."""
    renders: dict[str, Path] = {}
    for ship_file in sorted((checkout / "src" / "data" / "ships").glob("*.json")):
        try:
            ship = json.loads(ship_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        vehicle = str(ship.get("vehicle_id") or "").strip().lower()
        ship_id = str(ship.get("id") or "").strip()
        if not vehicle or not ship_id:
            continue
        top = checkout / "public" / "ships" / ship_id / f"{ship_id}-top.png"
        if top.is_file():
            renders.setdefault(vehicle, top)
    return renders


def top_view(render: Path) -> Image.Image:
    """The render trimmed, nose up, brightened and shrunk."""
    image = Image.open(render).convert("RGBA")
    box = image.getbbox()
    if box:
        image = image.crop(box)
    image = image.transpose(Image.Transpose.ROTATE_270)
    image.thumbnail((SIZE, SIZE), Image.Resampling.LANCZOS)
    alpha = image.getchannel("A")
    image = ImageEnhance.Brightness(image.convert("RGB")).enhance(BRIGHTEN)
    image.putalpha(alpha)
    return image


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("checkout", type=Path, help="a Battlestations checkout")
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)
    renders = ship_renders(args.checkout)
    if not renders:
        print(f"No ship renders found under {args.checkout}", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    for old in args.out.glob("*.webp"):
        if old.stem not in renders:
            old.unlink()
    for vehicle, render in sorted(renders.items()):
        top_view(render).save(args.out / f"{vehicle}.webp", "WEBP", quality=WEBP_QUALITY)
    print(f"Wrote {len(renders)} top views to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
