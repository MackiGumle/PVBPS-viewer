"""The swarm as Christmas lights: glowing bulbs that fly smoothly to the files they visit, fading
trails of their recent jumps, and a gold star on the current best individual."""

from __future__ import annotations

import math
from collections import deque

import arcade
import numpy as np
from PIL import Image

import mftview

from .layers import WORLD, Layer, View
from .palette import BULBS, STAR_GOLD
from .source import Run, State

TRAIL_EPOCHS = 24    # how many recent positions each trail shows
EASE = 7.0           # higher = lights reach their target faster

# Sizes follow the disk: they are measured in "typical houses" (see `typical_house`), so they
# zoom with the town, and are clamped to a pixel range so lights stay visible on a disk with
# millions of sub-pixel houses and don't swallow the screen on a disk with a few big ones.
BULB_HOUSES, BULB_PX = 2.0, (18.0, 90.0)       # bulb diameter, glow included
TRAIL_HOUSES, TRAIL_PX = 0.12, (1.0, 6.0)      # newest trail segment width
STAR_OF_BULB = 0.5                             # star radius as a fraction of the bulb size


def typical_house(layout) -> float:
    """Side (world units) a house would have if every file of the layout had the same area."""
    flags = np.asarray(layout.flags)
    files = ((flags & mftview.FLAG_IN_LAYOUT) != 0) & ((flags & mftview.FLAG_DIR) == 0)
    return WORLD / math.sqrt(max(int(files.sum()), 1))


def on_screen(houses: float, unit: float, zoom: float, limits: tuple[float, float]) -> float:
    """`houses` typical houses in screen pixels at `zoom`, clamped to `limits`."""
    lo, hi = limits
    return min(max(houses * unit * zoom, lo), hi)


def _glow_texture(size: int = 64) -> arcade.Texture:
    """A white radial glow; sprites tint it with their bulb colour. Premultiplied alpha:
    additive blending adds the RGB as-is, so the RGB itself must fade out with distance."""
    r = np.linspace(-1.0, 1.0, size)
    d = np.sqrt(r[None, :] ** 2 + r[:, None] ** 2)
    core = np.clip(1.0 - d / 0.22, 0.0, 1.0) ** 0.5
    halo = np.exp(-(d / 0.42) ** 2) * 0.75
    a = np.clip(np.maximum(core, halo), 0.0, 1.0)
    a[d >= 1.0] = 0.0
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., :3] = (a * 255).astype(np.uint8)[..., None]
    rgba[..., 3] = (a * 255).astype(np.uint8)
    return arcade.Texture(Image.fromarray(rgba, "RGBA"), hash="snowglobe-bulb-glow-pm")


def _shade_texture(size: int = 64) -> arcade.Texture:
    """A soft dark disc drawn (normally blended) under each bulb, so the additive glow stands
    out on bright houses too instead of saturating into them."""
    r = np.linspace(-1.0, 1.0, size)
    d = np.sqrt(r[None, :] ** 2 + r[:, None] ** 2)
    a = np.clip(1.0 - d, 0.0, 1.0) ** 1.5 * 0.75
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., :3] = 8
    rgba[..., 3] = (a * 255).astype(np.uint8)
    return arcade.Texture(Image.fromarray(rgba, "RGBA"), hash="snowglobe-bulb-shade")


def star_points(cx: float, cy: float, r_out: float, r_in: float, angle: float) -> list[tuple[float, float]]:
    pts = []
    for k in range(10):
        r = r_out if k % 2 == 0 else r_in
        a = angle + math.pi / 2 + k * math.pi / 5
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


class SwarmLayer(Layer):
    def __init__(self, ctx: arcade.ArcadeContext, view: View):
        self.ctx = ctx
        self.view = view
        self.texture = _glow_texture()
        self.shade_texture = _shade_texture()
        self.sprites = arcade.SpriteList()
        self.shades = arcade.SpriteList()
        self.pos = np.zeros((0, 2))       # current (eased) positions, world units
        self.target = np.zeros((0, 2))
        self.trails: deque = deque(maxlen=TRAIL_EPOCHS)  # each entry: (pop, 2) world positions
        self.best: int | None = None
        self.fitness = np.zeros(0)
        self.unit = WORLD / 30.0  # typical house side in world units; set per run

    def on_run(self, run: Run) -> None:
        pop = run.live.pop
        self.unit = typical_house(run.layout)
        self.sprites = arcade.SpriteList()
        self.shades = arcade.SpriteList()
        for i in range(pop):
            s = arcade.Sprite(self.texture)
            s.color = BULBS[i % len(BULBS)]
            self.sprites.append(s)
            self.shades.append(arcade.Sprite(self.shade_texture))
        self.pos = np.full((pop, 2), WORLD / 2.0)
        self.target = self.pos.copy()
        self.trails.clear()
        self.best = None

    def positions(self) -> np.ndarray:
        return self.pos

    def update(self, dt: float, state: State, epochs: list) -> None:
        if not len(self.sprites):
            return
        for e in epochs:
            p = np.stack([e.x, e.y], axis=1).astype(np.float64) * WORLD
            self.trails.append(p)
            self.target = p
            ok = e.file != mftview.NONE
            self.fitness = np.where(ok, e.fitness, -np.inf)
            self.best = int(np.argmax(self.fitness)) if ok.any() else None
        if self.pos.shape != self.target.shape:
            self.pos = self.target.copy()
        self.pos += (self.target - self.pos) * (1.0 - math.exp(-EASE * dt))

        scale = self.bulb_px() / self.texture.width / max(self.view.zoom, 1e-9)
        t = self.view.time
        for i, (s, sh) in enumerate(zip(self.sprites, self.shades)):
            s.position = sh.position = (float(self.pos[i, 0]), float(self.pos[i, 1]))
            sh.scale = scale
            twinkle = 0.85 + 0.15 * math.sin(t * 4.0 + i * 1.7)
            s.scale = scale * twinkle
            s.alpha = int(200 + 55 * twinkle) if twinkle <= 1 else 255

    def bulb_px(self) -> float:
        return on_screen(BULB_HOUSES, self.unit, self.view.zoom, BULB_PX)

    def draw_world(self) -> None:
        if not len(self.sprites):
            return
        z = max(self.view.zoom, 1e-9)
        if self.view.show_trails and len(self.trails) > 1:
            hist = list(self.trails)
            width = on_screen(TRAIL_HOUSES, self.unit, z, TRAIL_PX) / z   # world units
            for age, (a, b) in enumerate(zip(hist[:-1], hist[1:])):
                fresh = (age + 1) / len(hist)          # 1 = newest segment
                pts = np.empty((a.shape[0] * 2, 2))
                pts[0::2], pts[1::2] = a, b
                arcade.draw_lines(pts.tolist(), (255, 230, 160, int(40 + 200 * fresh)), line_width=width * (0.35 + 0.65 * fresh))
        self.shades.draw()
        self.sprites.draw(blend_function=self.ctx.BLEND_ADDITIVE)
        if self.best is not None:
            x, y = self.pos[self.best]
            r = self.bulb_px() * STAR_OF_BULB / z
            arcade.draw_polygon_filled(star_points(x, y, r, r * 0.45, self.view.time * 0.8), STAR_GOLD)
            arcade.draw_polygon_outline(star_points(x, y, r, r * 0.45, self.view.time * 0.8), (255, 250, 220), 1.5 / z)

    def nearest(self, wx: float, wy: float, max_px: float | None = None) -> int | None:
        """The individual closest to a world point, if within `max_px` screen pixels (default:
        the bulb's radius)."""
        if not len(self.sprites):
            return None
        max_px = self.bulb_px() * 0.4 if max_px is None else max_px
        d = np.hypot(self.pos[:, 0] - wx, self.pos[:, 1] - wy) * self.view.zoom
        i = int(np.argmin(d))
        return i if d[i] <= max_px else None
