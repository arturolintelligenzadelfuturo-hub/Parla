"""Draw the Parlà brand images with Pillow (no external design tool needed).

    python3 tools/make_brand.py

Writes:
  packaging/files/icons/parla-{48,64,128,256,512}.png   installed app icon
  packaging/files/parla.svg                             scalable icon (PNG inside)
  parla-icona.png                                       512 px preview
  src/parla/data/parla-128.png                          icon used inside the window
  src/parla/data/titolo.png (+ titolo.txt)              "PARLÀ" title in the logo's tube letters
  src/parla/data/sfondo.png                             window background (black/grey gradient)
  src/parla/data/crediti.png                            ARTURO artwork for the credits window

Style: rounded square, black with a grey gradient, a glossy white "P" drawn
as a tube whose bowl ends like a speech bubble, and a glowing cyan sine wave
across it. The title uses the same white tube for A, R, L, À.
"""
from __future__ import annotations

import base64
import io
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
TWS = ROOT / "assets/logo-tws.jpg"
ARTWORK = ROOT / "assets/arturo-ritratto.png"    # ARTURO artwork (portrait + badge), shown in the credits
# Part of the artwork shown in the credits
ARTWORK_BOX = (0.0, 0.0, 1.0, 0.84)   # whole picture, bottom strip (generator watermark) cut off

GREY_TOP, GREY_MID, BLACK = (78, 78, 84), (34, 34, 38), (6, 6, 7)
CYAN = (60, 235, 255)
# Window background: black with a grey gradient, like the icon
BG_TOP, BG_MID, BG_BOTTOM = (44, 44, 48), (22, 22, 25), (8, 8, 9)


def gradient(size, stops, angle_deg=45):
    """Linear gradient through colour stops; 90 = top to bottom, 45 = top-left to bottom-right."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a = math.radians(angle_deg)
    proj = xx * math.cos(a) + yy * math.sin(a)
    t = (proj - proj.min()) / max(1e-6, proj.max() - proj.min())
    out = np.zeros((h, w, 3), np.float32)
    pos = np.linspace(0, 1, len(stops))
    for c in range(3):
        out[..., c] = np.interp(t, pos, [s[c] for s in stops])
    return Image.fromarray(out.astype(np.uint8), "RGB")


# ----------------------------------------------------------------- the P --
def p_path(u: float):
    """Centre line of the P in a unit box (0..1): stem on the left, round bowl on the right.

    Returns (points, tail): the bowl comes back towards the stem and ends with a
    small pointed speech-bubble tail (start, tip)."""
    cx, cy, r = 0.56, 0.37, 0.24
    stem_x = cx - r
    pts = [(stem_x, 0.9), (stem_x, cy)]
    for i in range(0, 69):                                     # from the left, over the top,
        a = math.radians(180 + i * 3.6)                        # round the right, to the bottom-left
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    ex, ey = pts[-1]
    tail = ((ex, ey), (stem_x + 0.125, cy + r + 0.075))
    return [(x * u, y * u) for x, y in pts], [(x * u, y * u) for x, y in tail]


def p_mask(size: int, stroke: float) -> Image.Image:
    """Mask of the P tube drawn at 4x for smooth edges."""
    k = 4
    big = Image.new("L", (size * k, size * k), 0)
    d = ImageDraw.Draw(big)
    pts, tail = p_path(size)
    pts = [(x * k, y * k) for x, y in pts]
    w = int(stroke * size * k)
    d.line(pts, fill=255, width=w, joint="curve")
    for x, y in (pts[0], pts[-1]):                              # round caps
        d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=255)
    (x0, y0), (x1, y1) = [(x * k, y * k) for x, y in tail]
    for i in range(41):                                         # tapering tail
        t = i / 40
        rr = w / 2 * (1 - 0.85 * t)
        x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=255)
    return big.resize((size, size), Image.LANCZOS)


def shaded_p(size: int, stroke: float = 0.12) -> Image.Image:
    """Glossy white P (RGBA) with soft 3D shading."""
    return shade_tube(p_mask(size, stroke), size * stroke)


def shade_tube(m: Image.Image, stroke_px: float) -> Image.Image:
    """Glossy white tube look for any stroke mask, lit from the top-left."""
    a = np.array(m, np.float32) / 255
    blur = np.array(m.filter(ImageFilter.GaussianBlur(stroke_px * 0.28)), np.float32) / 255
    gy, gx = np.gradient(blur)
    light = -(gx * -0.7 + gy * -0.7)                     # light from the top-left
    light = light / (np.abs(light).max() + 1e-6)
    base = np.array(gradient(m.size, [(255, 255, 255), (232, 234, 240)], 45), np.float32)
    col = base + light[..., None] * np.array([18, 30, 26])
    col -= (1 - blur)[..., None] * np.array([40, 36, 30]) * a[..., None]   # soft grey edges
    col = col.clip(0, 255)
    out = np.dstack([col, a * 255]).astype(np.uint8)
    p = Image.fromarray(out, "RGBA")
    # bright highlight line along the upper-left of the tube
    off = max(1, int(stroke_px * 0.1))
    hl = ImageChops.subtract(m, ImageChopsOffset(m, off, off))
    hl = hl.filter(ImageFilter.GaussianBlur(stroke_px * 0.035))
    white = Image.new("RGBA", m.size, (255, 255, 255, 0))
    white.putalpha(hl.point(lambda v: int(v * 0.9)))
    return Image.alpha_composite(p, white)


def ImageChopsOffset(img, dx, dy):
    out = Image.new(img.mode, img.size, 0)
    out.paste(img, (dx, dy))
    return out


def sine_wave(size: int, glow: float = 1.0) -> Image.Image:
    """Cyan sine wave with a Gaussian envelope, across the P bowl (RGBA)."""
    k = 4
    s = size * k
    cx, cy, r = 0.56, 0.37, 0.24
    x_start, x_end = (cx - r - 0.1) * s, (cx + r * 0.78) * s
    ymid = cy * s
    pts = []
    n = 300
    for i in range(n + 1):
        t = i / n
        x = x_start + t * (x_end - x_start)
        env = math.exp(-((t - 0.5) / 0.25) ** 2)
        y = ymid - env * r * s * 0.55 * math.sin(t * 2 * math.pi * 4.5 + 0.3)
        pts.append((x, y))
    line = Image.new("L", (s, s), 0)
    ImageDraw.Draw(line).line(pts, fill=255, width=max(2, int(s * 0.016)), joint="curve")
    line = line.resize((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    for radius, strength in ((size * 0.035, 1.1), (size * 0.012, 1.4)):
        g = Image.new("RGBA", (size, size), (*CYAN, 0))
        g.putalpha(line.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: min(255, int(v * strength * glow * 2))))
        out = Image.alpha_composite(out, g)
    core = Image.new("RGBA", (size, size), (215, 252, 255, 0))
    core.putalpha(line)
    return Image.alpha_composite(out, core)


def logo_p(size: int, shadow: bool = True, stroke: float = 0.12) -> Image.Image:
    """The P with its wave on a transparent background (box of ``size`` px)."""
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    p = shaded_p(size, stroke)
    if shadow:
        sh = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        sh.putalpha(p.getchannel("A").filter(ImageFilter.GaussianBlur(size * 0.025)).point(lambda v: int(v * 0.45)))
        out = Image.alpha_composite(out, ImageChopsOffset(sh, int(size * 0.01), int(size * 0.025)))
    out = Image.alpha_composite(out, p)
    return Image.alpha_composite(out, sine_wave(size))


def app_icon(size: int = 1024) -> Image.Image:
    s = size
    icon = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    m, r = int(s * 0.06), int(s * 0.2)
    shape = Image.new("L", (s, s), 0)
    ImageDraw.Draw(shape).rounded_rectangle((m, m, s - m, s - m), radius=r, fill=255)
    shadow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    shadow.putalpha(shape.filter(ImageFilter.GaussianBlur(s / 40)).point(lambda v: int(v * 0.45)))
    icon = Image.alpha_composite(icon, ImageChopsOffset(shadow, 0, s // 60))
    bg = gradient((s, s), [GREY_TOP, GREY_MID, BLACK], 60).convert("RGBA")
    bg.putalpha(shape)
    icon = Image.alpha_composite(icon, bg)
    rim_w = max(2, s // 140)
    rim = ImageChops.subtract(shape, shape.filter(ImageFilter.MinFilter(rim_w * 2 + 1)))
    rr = Image.new("RGBA", (s, s), (190, 190, 200, 0))
    rr.putalpha(rim.point(lambda v: int(v * 0.45)))
    icon = Image.alpha_composite(icon, rr)
    p = logo_p(int(s * 0.8))
    icon.alpha_composite(p, ((s - p.width) // 2 + int(s * 0.03), int(s * 0.12)))
    return icon


# ------------------------------------------------------- title letters --
def _r_lines():
    bowl = [(0.33 + 0.25 * math.cos(math.radians(a)), 0.25 + 0.25 * math.sin(math.radians(a)))
            for a in range(-90, 91, 6)]
    return [[(0, 1), (0, 0), (0.33, 0)] + bowl + [(0, 0.5)], [(0.3, 0.5), (0.66, 1)]]


# Centre lines with cap height 1 (y down): letter -> list of polylines
LETTERS = {
    "A": [[(0, 1), (0.41, 0), (0.82, 1)], [(0.19, 0.64), (0.63, 0.64)]],
    "R": _r_lines(),
    "L": [[(0, 0), (0, 1), (0.5, 1)]],
    "À": [[(0, 1), (0.41, 0), (0.82, 1)], [(0.19, 0.64), (0.63, 0.64)], [(0.25, -0.38), (0.45, -0.18)]],
}


def letter_mask(ch: str, cap: float, stroke: float) -> tuple[Image.Image, int]:
    """Tube letter mask; returns (mask, y of the cap baseline edge in the mask)."""
    pad, top = stroke, 0.45 * cap
    img = Image.new("L", (int(cap * 0.9 + 2 * pad), int(cap + top + 2 * pad)), 0)
    d = ImageDraw.Draw(img)
    w = int(stroke)
    for line in LETTERS[ch]:
        pts = [(pad + x * cap, pad + top + y * cap) for x, y in line]
        d.line(pts, fill=255, width=w, joint="curve")
        for x, y in pts:
            d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=255)
    return img, int(pad + top + cap + w / 2)


def title_image(cap_px: int = 34) -> tuple[Image.Image, int, int]:
    """"PARLÀ": the logo P with its wave + tube letters A R L À, widely spaced.

    Returns (image, x of the P letter's left edge, y of the letters' bottom edge)."""
    k = 4
    box = int(cap_px / 0.83 * k)
    p = logo_p(box, shadow=False, stroke=0.16)
    lb = shaded_p(box, 0.16).getchannel("A").getbbox()        # the letter alone
    stroke = 0.16 * box
    cap = (lb[3] - lb[1]) - stroke                             # centre-line height for ARLÀ
    gap = int(0.42 * (lb[3] - lb[1]))
    room = int(0.6 * cap)                                      # above the P, for the accent of À
    canvas = Image.new("RGBA", (int(p.width + 4 * (cap + gap + 3 * stroke)), p.height + room), (0, 0, 0, 0))
    canvas.alpha_composite(p, (0, room))
    bottom = lb[3] + room
    x = lb[2] + gap
    for ch in "ARLÀ":
        m, base = letter_mask(ch, cap, stroke)
        tube = shade_tube(m, stroke)
        bb = m.getbbox()
        canvas.alpha_composite(tube, (x - bb[0], bottom - base))
        x += bb[2] - bb[0] + gap
    crop = canvas.getbbox()
    out = canvas.crop(crop)
    small = out.resize((out.width // k, out.height // k), Image.LANCZOS)
    return small, (lb[0] - crop[0]) // k, (bottom - crop[1]) // k


def coffee_cup(size: int = 18, colour=(255, 201, 77)) -> Image.Image:
    """Small espresso cup with steam, for the "coffee" button."""
    k = 8
    s = size * k
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = (*colour, 255)
    w = int(s * 0.09)
    d.rounded_rectangle((s * 0.12, s * 0.42, s * 0.68, s * 0.86), radius=s * 0.14, fill=c)     # cup
    d.arc((s * 0.56, s * 0.48, s * 0.88, s * 0.74), -90, 90, fill=c, width=w)                 # handle
    d.line((s * 0.04, s * 0.94, s * 0.8, s * 0.94), fill=c, width=w)                           # saucer
    for x in (0.3, 0.5):                                                                       # steam
        d.line([(s * x, s * 0.34), (s * (x - 0.05), s * 0.24), (s * x, s * 0.14), (s * (x - 0.04), s * 0.04)],
               fill=c, width=int(w * 0.8), joint="curve")
    return img.resize((size, size), Image.LANCZOS)


def window_background(width: int, height: int) -> Image.Image:
    """Window background: the icon's black/grey gradient, nothing else."""
    return gradient((width, height), [BG_TOP, BG_MID, BG_BOTTOM], 70)


def credits_artwork(width: int = 540) -> Image.Image:
    """The ARTURO artwork cropped for the credits window."""
    art = Image.open(ARTWORK).convert("RGB")
    l, t, r, b = ARTWORK_BOX
    art = art.crop((int(l * art.width), int(t * art.height), int(r * art.width), int(b * art.height)))
    return art.resize((width, round(art.height * width / art.width)), Image.LANCZOS)


def main() -> None:
    big = app_icon(1024)
    icons = ROOT / "packaging/files/icons"
    for n in (48, 64, 128, 256, 512):
        big.resize((n, n), Image.LANCZOS).save(icons / f"parla-{n}.png", optimize=True)
    big.resize((512, 512), Image.LANCZOS).save(ROOT / "parla-icona.png", optimize=True)
    big.resize((128, 128), Image.LANCZOS).save(ROOT / "src/parla/data/parla-128.png", optimize=True)
    buf = io.BytesIO()
    big.resize((512, 512), Image.LANCZOS).save(buf, "PNG", optimize=True)
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
           'width="512" height="512" viewBox="0 0 512 512">'
           f'<image width="512" height="512" xlink:href="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}"/>'
           '</svg>\n')
    (ROOT / "packaging/files/parla.svg").write_text(svg)
    title, left, bottom = title_image(34)
    title.save(ROOT / "src/parla/data/titolo.png", optimize=True)
    (ROOT / "src/parla/data/titolo.txt").write_text(f"{left} {bottom}\n")   # read by gui.py
    coffee_cup().save(ROOT / "src/parla/data/tazzina.png", optimize=True)
    window_background(552, 698).save(ROOT / "src/parla/data/sfondo.png", optimize=True)
    if ARTWORK.exists():
        credits_artwork().save(ROOT / "src/parla/data/crediti.png", optimize=True)
    print("ok title", title.size, left, bottom)


if __name__ == "__main__":
    main()
