"""Draws the Snow Globe icon (a globe with a lit house, a tree and snow) and saves it as a
multi-size .ico. Run once; the result is kept in assets/ and copied to ..\\MFT\\assets\\.

    .venv\\Scripts\\python tools\\make_icon.py
"""

from __future__ import annotations

import os
import random
import shutil

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "assets", "snowglobe.ico")
MFT_COPY = os.path.join(HERE, "..", "..", "MFT", "assets", "snowglobe.ico")
S = 1024  # drawn large, scaled down for every icon size


def draw() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy, r = S // 2, int(S * 0.44), int(S * 0.40)

    # glass: night-blue gradient disc
    for k in range(r, 0, -4):
        t = k / r
        d.ellipse((cx - k, cy - k, cx + k, cy + k), fill=(int(20 + 30 * (1 - t)), int(34 + 50 * (1 - t)), int(90 + 70 * (1 - t)), 255))
    # snow ground inside the globe
    d.chord((cx - r, cy - r, cx + r, cy + r), 25, 155, fill=(232, 238, 250, 255))
    # house with a lit window and a snowy roof
    hx, hy, hw, hh = cx - int(r * 0.45), cy + int(r * 0.05), int(r * 0.48), int(r * 0.38)
    d.rectangle((hx, hy, hx + hw, hy + hh), fill=(176, 32, 44, 255))
    d.polygon([(hx - 30, hy + 4), (hx + hw // 2, hy - int(hh * 0.75)), (hx + hw + 30, hy + 4)], fill=(245, 248, 255, 255))
    d.rectangle((hx + hw * 0.18, hy + hh * 0.25, hx + hw * 0.48, hy + hh * 0.6), fill=(255, 214, 110, 255))
    # pine tree with a gold star
    tx, tb = cx + int(r * 0.38), cy + int(r * 0.45)
    for i, w in enumerate((0.30, 0.24, 0.17)):
        y0 = tb - int(r * (0.18 + 0.22 * i))
        d.polygon([(tx - int(r * w), y0), (tx, y0 - int(r * 0.38)), (tx + int(r * w), y0)], fill=(28, 120, 70, 255))
    sy = tb - int(r * 0.97)
    d.regular_polygon((tx, sy, int(r * 0.09)), 5, fill=(255, 205, 60, 255))
    # snowflakes
    rnd = random.Random(3)
    for _ in range(70):
        a, b = rnd.uniform(-1, 1), rnd.uniform(-1, 0.4)
        if a * a + b * b < 0.85:
            x, y, s = cx + a * r, cy + b * r, rnd.uniform(5, 13)
            d.ellipse((x - s, y - s, x + s, y + s), fill=(255, 255, 255, 230))
    # glass rim and highlight
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(210, 228, 255, 255), width=18)
    hl = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(hl).arc((cx - r + 60, cy - r + 60, cx + r - 60, cy + r - 60), 200, 250, fill=(255, 255, 255, 170), width=34)
    img.alpha_composite(hl.filter(ImageFilter.GaussianBlur(6)))
    # wooden base
    by = cy + r - 30
    d.polygon([(cx - r * 0.75, by), (cx + r * 0.75, by), (cx + r * 0.9, S - 40), (cx - r * 0.9, S - 40)], fill=(120, 62, 30, 255))
    d.rectangle((cx - r * 0.82, by + 50, cx + r * 0.82, by + 80), fill=(214, 168, 64, 255))
    return img


def main() -> None:
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    draw().save(OUT, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    os.makedirs(os.path.dirname(MFT_COPY), exist_ok=True)
    shutil.copyfile(OUT, MFT_COPY)
    print(f"wrote {os.path.normpath(OUT)} and {os.path.normpath(MFT_COPY)}")


if __name__ == "__main__":
    main()
