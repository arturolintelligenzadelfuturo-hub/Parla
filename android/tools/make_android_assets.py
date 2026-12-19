"""Images of the Android app, made from Giorgio's logo files (like tools/make_reload.py).

    pip install cairosvg pillow && python3 android/tools/make_android_assets.py

Writes into android/app/src/main/res:
  drawable-nodpi/logo_tasto.png      the big button: logo WITHOUT the wave (WaveLogoView draws the moving wave)
  drawable-nodpi/badge_arturo.png    small round ARTURO badge for the footer
  drawable-nodpi/ic_launcher_fg.png  adaptive icon foreground (logo with wave, enlarged so the mask hides its frame)
  mipmap-*/ic_launcher.png           classic icons for old launchers (logo with wave)
  drawable-nodpi/crediti.jpg         the ARTURO Project Studio artwork for the credits, generator mark removed

The badge and the credits come from assets/arturo-project-studio.png, as on the desktop (tools/make_reload.py).
"""
from __future__ import annotations

import io
from pathlib import Path

import cairosvg
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"
RES = ROOT / "android/app/src/main/res"


def svg_png(svg: Path, size: int) -> Image.Image:
    data = cairosvg.svg2png(url=str(svg), output_width=size, output_height=size)
    return Image.open(io.BytesIO(data)).convert("RGBA")


ARTWORK = ASSETS / "arturo-project-studio.png"
BADGE_CIRCLE = (2158, 722, 392)        # centre x, y and radius of the badge in the artwork (as make_reload.py)


def round_badge(size: int) -> Image.Image:
    cx, cy, r = BADGE_CIRCLE
    big = Image.open(ARTWORK).convert("RGBA").crop((cx - r, cy - r, cx + r, cy + r))
    big = big.resize((size * 4, size * 4), Image.LANCZOS)
    mask = Image.new("L", big.size, 0)
    ImageDraw.Draw(mask).ellipse((2, 2, big.width - 3, big.height - 3), fill=255)
    big.putalpha(mask)
    return big.resize((size, size), Image.LANCZOS)


# Bottom-right corner of the banner that holds the image generator's mark (share of w/h).
MARK_BOX = (0.86, 0.88, 1.0, 1.0)


def credits_banner(src: Path, width: int = 1200) -> Image.Image:
    art = Image.open(src).convert("RGB")
    l, t, _r, _b = MARK_BOX
    box = (int(l * art.width), int(t * art.height), art.width, art.height)
    ImageDraw.Draw(art).rectangle(box, fill=art.getpixel((box[0] - 4, box[1] - 4)))
    return art.resize((width, round(art.height * width / art.width)), Image.LANCZOS)


def main() -> None:
    nodpi = RES / "drawable-nodpi"
    nodpi.mkdir(parents=True, exist_ok=True)
    svg_png(ASSETS / "parla-logo-senza-onda.svg", 512).save(nodpi / "logo_tasto.png")
    round_badge(96).save(nodpi / "badge_arturo.png")
    # Adaptive icon: 432 px = 108 dp at xxxhdpi; the launcher shows the middle 2/3.
    fg = svg_png(ASSETS / "parla-logo.svg", 540).crop((54, 54, 486, 486))
    fg.save(nodpi / "ic_launcher_fg.png")
    for folder, px in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
        out = RES / f"mipmap-{folder}"
        out.mkdir(parents=True, exist_ok=True)
        svg_png(ASSETS / "parla-logo.svg", px).save(out / "ic_launcher.png")
    credits_banner(ARTWORK).save(nodpi / "crediti.jpg", quality=88)


if __name__ == "__main__":
    main()
