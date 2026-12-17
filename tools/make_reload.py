"""Images of the 0.15 "Reload" window, made from Giorgio's logo files.

    pip install cairosvg pillow && python3 tools/make_reload.py

Reads assets/parla-logo.svg, assets/parla-logo-senza-onda.svg, assets/arturo-badge.png and
assets/arturo-ritratto.png. Writes:
  packaging/files/icons/parla-{48,64,128,256,512}.png, packaging/files/parla.svg   app icon (logo with wave)
  src/parla/data/parla-128.png                                  same logo
  src/parla/data/logo-tasto.png       the big button: logo WITHOUT the wave (gui.py draws the moving wave)
  src/parla/data/badge-arturo.png     small round ARTURO badge for the footer
  src/parla/data/crediti.png          the ARTURO artwork for the credits, with the generator mark removed
"""
from __future__ import annotations

import io
from pathlib import Path

import cairosvg
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
DATA = ROOT / "src/parla/data"
BUTTON_PX = 176          # must match gui.LOGO_PX
BADGE_PX = 30            # must match gui.BADGE_PX
CREDITS_W = 560
# Bottom-right corner of the artwork that holds the image generator's mark (share of w/h).
MARK_BOX = (0.86, 0.87, 1.0, 1.0)


def svg_png(svg: Path, size: int) -> Image.Image:
    return Image.open(io.BytesIO(cairosvg.svg2png(url=str(svg), output_width=size, output_height=size))).convert("RGBA")


def round_badge(size: int) -> Image.Image:
    big = Image.open(ASSETS / "arturo-badge.png").convert("RGBA").resize((size * 4, size * 4), Image.LANCZOS)
    mask = Image.new("L", big.size, 0)
    ImageDraw.Draw(mask).ellipse((2, 2, big.width - 3, big.height - 3), fill=255)
    big.putalpha(mask)
    return big.resize((size, size), Image.LANCZOS)


def credits_artwork(width: int = CREDITS_W) -> Image.Image:
    art = Image.open(ASSETS / "arturo-ritratto.png").convert("RGB")
    l, t, r, b = MARK_BOX
    box = (int(l * art.width), int(t * art.height), art.width, art.height)
    ImageDraw.Draw(art).rectangle(box, fill=art.getpixel((box[0] - 4, box[1] - 4)))
    return art.resize((width, round(art.height * width / art.width)), Image.LANCZOS)


def main() -> None:
    logo = ASSETS / "parla-logo.svg"
    icons = ROOT / "packaging/files/icons"
    for n in (48, 64, 128, 256, 512):
        svg_png(logo, n).save(icons / f"parla-{n}.png", optimize=True)
    svg_png(logo, 128).save(DATA / "parla-128.png", optimize=True)
    text = logo.read_text("utf-8")
    (ROOT / "packaging/files/parla.svg").write_text(text if text.endswith("\n") else text + "\n")
    svg_png(ASSETS / "parla-logo-senza-onda.svg", BUTTON_PX).save(DATA / "logo-tasto.png", optimize=True)
    round_badge(BADGE_PX).save(DATA / "badge-arturo.png", optimize=True)
    credits_artwork().save(DATA / "crediti.png", optimize=True)
    print("ok")


if __name__ == "__main__":
    main()
