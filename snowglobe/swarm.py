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

BULB_PX = 36         # on-screen bulb size (glow included), independent of zoom
TRAIL_EPOCHS = 24    # how many recent positions each trail shows
EASE = 7.0           # higher = lights reach their target faster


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
        self.sprites = arcade.SpriteList()
        self.pos = np.zeros((0, 2))       # current (eased) positions, world units
        self.target = np.zeros((0, 2))
        self.trails: deque = deque(maxlen=TRAIL_EPOCHS)  # each entry: (pop, 2) world positions
        self.best: int | None = None
        self.fitness = np.zeros(0)

    def on_run(self, run: Run) -> None:
        pop = run.live.pop
        self.sprites = arcade.SpriteList()
        for i in range(pop):
            s = arcade.Sprite(self.texture)
            s.color = BULBS[i % len(BULBS)]
            self.sprites.append(s)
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

        scale = BULB_PX / self.texture.width / max(self.view.zoom, 1e-9)
        t = self.view.time
        for i, s in enumerate(self.sprites):
            s.position = (float(self.pos[i, 0]), float(self.pos[i, 1]))
            twinkle = 0.85 + 0.15 * math.sin(t * 4.0 + i * 1.7)
            s.scale = scale * twinkle
            s.alpha = int(200 + 55 * twinkle) if twinkle <= 1 else 255

    def draw_world(self) -> None:
        if not len(self.sprites):
            return
        z = max(self.view.zoom, 1e-9)
        if self.view.show_trails and len(self.trails) > 1:
            hist = list(self.trails)
            for age, (a, b) in enumerate(zip(hist[:-1], hist[1:])):
                fresh = (age + 1) / len(hist)          # 1 = newest segment
                pts = np.empty((a.shape[0] * 2, 2))
                pts[0::2], pts[1::2] = a, b
                arcade.draw_lines(pts.tolist(), (255, 230, 160, int(40 + 200 * fresh)), line_width=1.0 + 2.0 * fresh)
        self.sprites.draw(blend_function=self.ctx.BLEND_ADDITIVE)
        if self.best is not None:
            x, y = self.pos[self.best]
            r = 16.0 / z
            arcade.draw_polygon_filled(star_points(x, y, r, r * 0.45, self.view.time * 0.8), STAR_GOLD)
            arcade.draw_polygon_outline(star_points(x, y, r, r * 0.45, self.view.time * 0.8), (255, 250, 220), 1.5)

    def nearest(self, wx: float, wy: float, max_px: float = 14.0) -> int | None:
        """The individual closest to a world point, if within `max_px` screen pixels."""
        if not len(self.sprites):
            return None
        d = np.hypot(self.pos[:, 0] - wx, self.pos[:, 1] - wy) * self.view.zoom
        i = int(np.argmin(d))
        return i if d[i] <= max_px else None
