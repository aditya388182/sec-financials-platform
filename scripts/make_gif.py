"""docs/demo.gif from the Cypress frames of web/cypress/shots/gif.cy.ts (make gif).
Run with a pinned Pillow without adding it to the project: uv run --no-project --with pillow==13.0.0 python scripts/make_gif.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
FRAMES = sorted((ROOT / "web/cypress/screenshots/gif.cy.ts").glob("gif-*.png"))
DURATIONS_MS = [1600, 1600, 2200, 2200, 2600, 3400]


def main() -> None:
    if not FRAMES:
        raise SystemExit("no frames: run the gif Cypress spec first (make gif)")
    images = []
    for f in FRAMES:
        im = Image.open(f).convert("RGB")
        im.thumbnail((960, 960))
        images.append(im.convert("P", palette=Image.Palette.ADAPTIVE, colors=128))
    out = ROOT / "docs/demo.gif"
    images[0].save(out, save_all=True, append_images=images[1:], duration=DURATIONS_MS[: len(images)], loop=0,
                   optimize=True)
    print(f"wrote {out.relative_to(ROOT)} ({len(images)} frames, {out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
