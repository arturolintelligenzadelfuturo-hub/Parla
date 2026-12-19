"""Images of the 0.15 "Reload" window, made from Giorgio's logo files.

    pip install cairosvg pillow && python3 tools/make_reload.py

Reads assets/parla-logo.svg, assets/parla-logo-senza-onda.svg and assets/arturo-project-studio.png
(Giorgio's ARTURO Project Studio artwork, badge in hand). Writes:
  packaging/files/icons/parla-{48,64,128,256,512}.png, packaging/files/parla.svg   app icon (logo with wave)
  src/parla/data/parla-128.png                                  same logo
  src/parla/data/logo-tasto.png       the big button: logo WITHOUT the wave (gui.py draws the moving wave)
  src/parla/data/badge-arturo.png     small round ARTURO badge for the footer
  src/parla/data/crediti.png          the ARTURO artwork for the credits, with the generator mark removed
  src/parla/data/ui/reload.png        the red "RELOAD" stamp beside the word "Parlà" (Giorgio, 18/12/2026)
  src/parla/data/ui/*.png             raised (embossed) buttons and sunken panels of the window, with soft
                                      shadows and a light top edge; gui.py writes the text on top
"""
from __future__ import annotations

import io
from pathlib import Path

import cairosvg
from PIL import Image, ImageDraw, ImageFilter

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


ARTWORK = ASSETS / "arturo-project-studio.png"
BADGE_CIRCLE = (2158, 722, 392)        # centre x, y and radius of the badge in the artwork


def round_badge(size: int) -> Image.Image:
    cx, cy, r = BADGE_CIRCLE
    big = Image.open(ARTWORK).convert("RGBA").crop((cx - r, cy - r, cx + r, cy + r))
    big = big.resize((size * 4, size * 4), Image.LANCZOS)
    mask = Image.new("L", big.size, 0)
    ImageDraw.Draw(mask).ellipse((2, 2, big.width - 3, big.height - 3), fill=255)
    big.putalpha(mask)
    return big.resize((size, size), Image.LANCZOS)


def credits_artwork(width: int = CREDITS_W) -> Image.Image:
    art = Image.open(ARTWORK).convert("RGB")
    l, t, r, b = MARK_BOX
    box = (int(l * art.width), int(t * art.height), art.width, art.height)
    ImageDraw.Draw(art).rectangle(box, fill=art.getpixel((box[0] - 4, box[1] - 4)))
    return art.resize((width, round(art.height * width / art.width)), Image.LANCZOS)


# ------------------------------------------------------------- embossed UI --
# Everything the window draws in relief, by size (must match gui.UI_SIZES). The body of each image
# starts SHADOW px from its top-left corner, so the window places it at (x - SHADOW, y - SHADOW).
SHADOW = 8
WIN_SIZE = (488, 640)
BUTTONS = {"lang": (128, 36), "menu": (42, 36), "action": (140, 40)}
THUMB = (214, 34)                      # the lit half of the Dettatura | Riunione switch
WELLS = {"switch": (440, 42, 13), "text": (440, 112, 14)}    # sunken panels: w, h, radius
LOGO_SHADOW = 176


def _rgb(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _mask(size, box, r, scale=4):
    """Anti-aliased rounded rectangle mask."""
    big = Image.new("L", (size[0] * scale, size[1] * scale), 0)
    ImageDraw.Draw(big).rounded_rectangle([v * scale for v in box], r * scale, fill=255)
    return big.resize(size, Image.LANCZOS)


def _vgrad(size, top, bottom):
    w, h = size
    col = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        col.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(_rgb(top), _rgb(bottom))))
    return col.resize((w, h))


def raised(w, h, r, top, bottom, edge="#5a5a64", drop=(3, 150, 5), outline="#050506"):
    """A button standing out of the window: drop shadow, gradient body, lit top edge."""
    W, H = w + 2 * SHADOW, h + 2 * SHADOW
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dy, alpha, blur = drop
    if alpha:
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh.putalpha(_mask((W, H), (SHADOW, SHADOW + dy, SHADOW + w, SHADOW + h + dy), r).point(lambda v: v * alpha // 255))
        img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(blur)))
    body = _vgrad((W, H), top, bottom).convert("RGBA")
    m = _mask((W, H), (SHADOW, SHADOW, SHADOW + w - 1, SHADOW + h - 1), r)
    body.putalpha(m)
    img = Image.alpha_composite(img, body)
    # light on the upper edge, fading down: the "relief"
    hl = Image.new("RGBA", (W, H), _rgb(edge) + (0,))
    ring = ImageChops_sub(m, _mask((W, H), (SHADOW + 1, SHADOW + 1.4, SHADOW + w - 2, SHADOW + h - 1.6), r - 1))
    fade = Image.linear_gradient("L").resize((W, H)).point(lambda v: 255 - v)
    fade = fade.crop((0, 0, W, H))
    hl.putalpha(ImageChops_mul(ring, fade))
    img = Image.alpha_composite(img, hl)
    # thin dark outline
    ol = Image.new("RGBA", (W, H), _rgb(outline) + (0,))
    outer = _mask((W, H), (SHADOW - 1, SHADOW - 1, SHADOW + w, SHADOW + h), r + 1)
    ol.putalpha(ImageChops_sub(outer, m).point(lambda v: v * 200 // 255))
    return Image.alpha_composite(ol, img)


def sunken(w, h, r, fill="#0d1424"):
    """A panel pressed into the window: dark inner shadow on top, light lip at the bottom."""
    W, H = w + 2 * SHADOW, h + 2 * SHADOW
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    m = _mask((W, H), (SHADOW, SHADOW, SHADOW + w - 1, SHADOW + h - 1), r)
    body = Image.new("RGBA", (W, H), _rgb(fill) + (0,))
    body.putalpha(m)
    img = Image.alpha_composite(img, body)
    # inner shadow: the outside of a slightly lowered shape, blurred, kept inside the panel
    inner = Image.new("L", (W, H), 255)
    inner.paste(0, mask=_mask((W, H), (SHADOW + 1, SHADOW + 4, SHADOW + w - 2, SHADOW + h + 2), r))
    inner = inner.filter(ImageFilter.GaussianBlur(3.5))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh.putalpha(ImageChops_mul(inner, m).point(lambda v: v * 210 // 255))
    img = Image.alpha_composite(img, sh)
    # light lip under the bottom edge
    lip = Image.new("RGBA", (W, H), (255, 255, 255, 0))
    below = ImageChops_sub(_mask((W, H), (SHADOW, SHADOW + 1.2, SHADOW + w - 1, SHADOW + h), r), m)
    lip.putalpha(below.point(lambda v: v * 40 // 255))
    return Image.alpha_composite(img, lip)


def ImageChops_sub(a, b):
    from PIL import ImageChops
    return ImageChops.subtract(a, b)


def ImageChops_mul(a, b):
    from PIL import ImageChops
    return ImageChops.multiply(a, b)


def window_bg(size=WIN_SIZE):
    """Black with a faint light from the top, like a dark brushed panel."""
    w, h = size
    img = _vgrad(size, "#15203a", "#060a14")
    glow = Image.new("L", size, 0)
    ImageDraw.Draw(glow).ellipse((-w * 0.3, -h * 0.45, w * 1.3, h * 0.55), fill=60)
    glow = glow.filter(ImageFilter.GaussianBlur(60))
    return Image.composite(Image.new("RGB", size, (30, 44, 78)), img, glow)


def logo_shadow(px=LOGO_SHADOW):
    W = px + 4 * SHADOW
    sh = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    m = _mask((W, W), (2 * SHADOW + 11, 2 * SHADOW + 20, 2 * SHADOW + px - 11, 2 * SHADOW + px - 2), 34)
    sh.putalpha(m.point(lambda v: v * 230 // 255))
    return sh.filter(ImageFilter.GaussianBlur(9))


RING_COLOURS = {"accent": "#40d2e3", "weak": "#f5a524", "rec": "#ff4d5e", "muted": "#a1a1aa", "line": "#2a3754"}
RING_PAD = 16            # must match gui.RING_PAD


def logo_ring(colour: str, px: int = LOGO_SHADOW) -> Image.Image:
    """Bright rounded border with a glow, around the logo while it listens."""
    W = px + 2 * RING_PAD
    box = (RING_PAD + 11 - 5, RING_PAD + 11 - 5, RING_PAD + px - 11 + 5, RING_PAD + px - 11 + 5)
    outer = _mask((W, W), box, 39)
    inner = _mask((W, W), (box[0] + 3, box[1] + 3, box[2] - 3, box[3] - 3), 36)
    line = ImageChops_sub(outer, inner)
    glow = line.filter(ImageFilter.GaussianBlur(5)).point(lambda v: min(255, v * 2))
    img = Image.new("RGBA", (W, W), _rgb(colour) + (0,))
    img.putalpha(Image.composite(line, glow, line))
    return img


RELOAD_RED = "#ff4d5e"    # gui.C["rec"]
RELOAD_FONT = ROOT / "packaging/files/fonts/Montserrat-Bold.ttf"


def reload_stamp(height: int = 27, angle: float = 7, colour: str = RELOAD_RED, scale: int = 4) -> Image.Image:
    """'RELOAD' in a rounded stamp outline, slightly tilted, on a transparent background."""
    from PIL import ImageFont
    h = height * scale
    font = ImageFont.truetype(str(RELOAD_FONT), round(h * 0.62))
    l, t, r, b = font.getbbox("RELOAD")
    pad_x, bw = round(h * 0.32), max(2, round(h * 0.09))
    w = (r - l) + 2 * pad_x
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((bw // 2, bw // 2, w - 1 - bw // 2, h - 1 - bw // 2), radius=round(h * 0.2),
                        outline=colour, width=bw)
    d.text((pad_x - l, (h - (b - t)) / 2 - t), "RELOAD", font=font, fill=colour)
    img = img.rotate(angle, expand=True, resample=Image.BICUBIC)
    return img.resize((max(1, img.width // scale), max(1, img.height // scale)), Image.LANCZOS)


def make_ui() -> None:
    ui = DATA / "ui"
    ui.mkdir(exist_ok=True)
    reload_stamp().save(ui / "reload.png", optimize=True)
    window_bg().save(ui / "sfondo.png", optimize=True)
    logo_shadow().save(ui / "logo-ombra.png", optimize=True)
    looks = {   # state: (top, bottom, edge, drop)
        "normal": ("#25324f", "#141c30", "#5d6f96", (3, 170, 5)),
        "hover": ("#2e3d5f", "#19233a", "#7f93bd", (4, 190, 6)),
        "pressed": ("#0f1526", "#1c2640", "#26324a", (1, 90, 2)),
    }
    for name, (w, h) in BUTTONS.items():
        for state, (top, bottom, edge, drop) in looks.items():
            raised(w, h, 11, top, bottom, edge, drop).save(ui / f"btn-{name}-{state}.png", optimize=True)
    raised(*THUMB, 10, "#7eeaf6", "#22a9bb", "#d8fbff", (2, 150, 4)).save(ui / "switch-on.png", optimize=True)
    for name, colour in RING_COLOURS.items():
        logo_ring(colour).save(ui / f"anello-{name}.png", optimize=True)
    for name, (w, h, r) in WELLS.items():
        sunken(w, h, r).save(ui / f"well-{name}.png", optimize=True)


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
    make_ui()
    print("ok")


if __name__ == "__main__":
    main()
