"""Ripit's logo: an evil saw blade (26 rounded teeth hooked to the right,
angry eyes with red pupils, a smirk). Drawn with Pillow, no image files needed.

- header_images(): the top half of the blade, for next to "RIPIT" in the header
  (one image per theme; the eyes are cut out, so any background shows through).
- app_icon(): the full blade on a dark rounded tile, for the window/taskbar.
- Run `python icon.py` to (re)write assets/ripit.png, .ico and .icns for the builds.

All shapes are defined on a 100 x 100 grid and scaled up.
"""
import math
import os

from PIL import Image, ImageDraw

DARK_BLADE = "#D8B48C"    # latte cream (Dark / Mocha)
LIGHT_BLADE = "#6F4A2E"   # espresso brown (Light / Latte)
TILE = "#241A15"          # dark roast, behind the app icon
PUPIL = "#E2553A"

_SUPERSAMPLE = 4          # draw big, shrink down = smooth edges


# ---------- geometry (100 x 100 grid) ----------
def _polar(r, a):
    return (50 + r * math.cos(a), 50 + r * math.sin(a))


def _lerp(p, q, t):
    return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)


def _quad(p0, c, p1, steps=10):
    """Points along a quadratic curve (excluding p0)."""
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        out.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0],
                    (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1]))
    return out


def blade_outline(n=26, R=48.5, r=40.5, lean=0.86, nose=0.98, undercut=0.80):
    """Teeth with a straight back, a round nose that overhangs, and an undercut front."""
    step = 2 * math.pi / n
    h = R - r
    pts = []
    for k in range(n):
        a = -math.pi / 2 + k * step
        v, v2 = _polar(r, a), _polar(r, a + step)
        tip = _polar(R, a + lean * step)
        back = _lerp(v, tip, 0.74)
        nose_front = _polar(R - 0.22 * h, a + nose * step)
        under = _polar(r + 0.30 * h, a + undercut * step)
        if k == 0:
            pts.append(v)
        pts.append(back)
        pts += _quad(back, tip, nose_front)
        pts += _quad(nose_front, under, v2)
    return pts


def eye_shapes(cx=50, cy=45, sp=14, w=15, h=10, pr=2.6):
    """Two angry almond eyes: (outline points, pupil centre, pupil radius)."""
    eyes = []
    for side in (-1, 1):
        x = cx + side * sp
        inner, outer = x - side * w / 2, x + side * w / 2
        start = (outer, cy - h * 0.55)
        corner = (inner, cy + h * 0.15)
        outline = [start, corner] + _quad(corner, (x, cy + h * 1.05), (outer, cy + h * 0.35))
        eyes.append((outline, (x + side * 0.6, cy + h * 0.22), pr))
    return eyes


SMIRK = [(39, 64)] + _quad((39, 64), (51, 70), (62, 59), steps=16)
SMIRK_WIDTH = 3.2


# ---------- drawing ----------
def _draw_blade(px, color):
    """Full blade as an RGBA image of px x px, eyes and smirk cut out."""
    big = px * _SUPERSAMPLE
    k = big / 100.0
    sc = lambda pts: [(x * k, y * k) for x, y in pts]

    mask = Image.new("L", (big, big), 0)
    d = ImageDraw.Draw(mask)
    d.polygon(sc(blade_outline()), fill=255)
    for outline, _, _ in eye_shapes():
        d.polygon(sc(outline), fill=0)
    d.line(sc(SMIRK), fill=0, width=round(SMIRK_WIDTH * k), joint="curve")
    for x, y in (SMIRK[0], SMIRK[-1]):           # round line caps
        rr = SMIRK_WIDTH * k / 2
        d.ellipse((x * k - rr, y * k - rr, x * k + rr, y * k + rr), fill=0)

    img = Image.new("RGBA", (big, big), color)
    img.putalpha(mask)
    d = ImageDraw.Draw(img)
    for _, (x, y), pr in eye_shapes():
        d.ellipse(((x - pr) * k, (y - pr) * k, (x + pr) * k, (y + pr) * k), fill=PUPIL)
    return img.resize((px, px), Image.LANCZOS)


def half_blade(width, color):
    """Top half of the blade (the logo next to the wordmark): width x width/2."""
    return _draw_blade(width, color).crop((0, 0, width, width // 2))


def header_images(width=120):
    """(light, dark) header logos, ready for customtkinter.CTkImage."""
    return half_blade(width, LIGHT_BLADE), half_blade(width, DARK_BLADE)


def app_icon(px=256):
    """Full blade on a dark rounded tile (window, taskbar, dock, .exe)."""
    big = px * _SUPERSAMPLE
    tile = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(tile).rounded_rectangle((0, 0, big - 1, big - 1), radius=big * 0.22, fill=TILE)
    tile = tile.resize((px, px), Image.LANCZOS)
    inset = round(px * 0.10)
    blade = _draw_blade(px - 2 * inset, DARK_BLADE)
    tile.alpha_composite(blade, (inset, inset))
    return tile


def write_assets(folder="assets"):
    """Writes ripit.png (512), ripit.ico (Windows) and ripit.icns (macOS)."""
    os.makedirs(folder, exist_ok=True)
    big = app_icon(1024)
    big.resize((512, 512), Image.LANCZOS).save(os.path.join(folder, "ripit.png"))
    big.save(os.path.join(folder, "ripit.ico"),
             sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    try:
        big.save(os.path.join(folder, "ripit.icns"))
    except Exception as err:   # older Pillow without ICNS writing
        print(f"Skipped ripit.icns: {err}")
    for name in ("ripit-header-dark.png", "ripit-header-light.png"):
        color = DARK_BLADE if "dark" in name else LIGHT_BLADE
        half_blade(512, color).save(os.path.join(folder, name))
    print(f"Wrote icons to {os.path.abspath(folder)}")


if __name__ == "__main__":
    write_assets(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets"))
