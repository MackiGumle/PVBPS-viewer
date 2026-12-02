"""The swarm as Christmas lights: glowing bulbs that drive along the streets to the files they
visit (`roads.Router`), garlands along the routes they took, and a gold star on the current best
individual."""

from __future__ import annotations

import math
from collections import deque
from typing import Callable

import arcade
import numpy as np

import mftview

from .glow import glow_texture, on_screen, soft_disc, star_points
from .layers import WORLD, Layer, View
from .palette import BULBS, STAR_GOLD
from .roads import cumulative, point_along, typical_house  # noqa: F401  (typical_house: re-export)
from .segments import SegmentBatch
from .source import Run, State

TRAIL_EPOCHS = 24    # how many recent routes each garland shows
EASE = 7.0           # higher = lights cover their remaining route faster

# Sizes follow the disk: they are measured in "typical houses" (`roads.typical_house`), so they
# zoom with the town, and are clamped to a pixel range so lights stay visible on a disk with
# millions of sub-pixel houses and don't swallow the screen on a disk with a few big ones.
BULB_HOUSES, BULB_PX = 2.0, (18.0, 90.0)       # bulb diameter, glow included
TRAIL_HOUSES, TRAIL_PX = 0.12, (1.0, 6.0)      # newest garland width
STAR_OF_BULB = 0.5                             # star radius as a fraction of the bulb size


class Drive:
    """One light's way ahead: a polyline and how far along it the light is. New routes are
    appended, so a light always finishes the streets it started instead of cutting corners."""

    def __init__(self, x: float, y: float):
        self.path = np.array([(x, y), (x, y)], dtype=np.float64)
        self.cum = cumulative(self.path)
        self.s = 0.0

    def position(self) -> tuple[float, float]:
        return point_along(self.path, self.cum, self.s)

    def extend(self, route: np.ndarray) -> None:
        """Appends `route` (it starts where the current path ends); drops what's driven."""
        here = np.array([self.position()])
        i = int(np.searchsorted(self.cum, self.s, side="right"))
        self.path = np.concatenate([here, self.path[i:], route[1:]])
        self.cum = cumulative(self.path)
        self.s = 0.0

    def advance(self, dt: float) -> None:
        left = self.cum[-1] - self.s
        self.s += left * (1.0 - math.exp(-EASE * dt))


class SwarmLayer(Layer):
    def __init__(self, ctx: arcade.ArcadeContext, view: View, city):
        self.ctx = ctx
        self.view = view
        self.city = city
        self.texture = glow_texture()
        self.shade_texture = soft_disc((8, 8, 8), 0.75, 1.5, "bulb-shade")
        self.sprites = arcade.SpriteList()
        self.shades = arcade.SpriteList()
        self.drives: list[Drive] = []
        self.pos = np.zeros((0, 2))       # current positions, world units
        self.last: list[tuple[float, float, int | None]] = []  # each light's latest target
        self.trails: deque = deque(maxlen=TRAIL_EPOCHS)  # each entry: one route per light
        self.best: int | None = None
        self.fitness = np.zeros(0)
        self.unit = WORLD / 30.0  # typical house side in world units; set per run
        self.route_listeners: list[Callable[[list[np.ndarray]], None]] = []
        self.garlands = SegmentBatch(ctx, 16_384)

    def on_run(self, run: Run) -> None:
        pop = run.live.pop
        self.unit = self.city.model.unit
        self.sprites = arcade.SpriteList()
        self.shades = arcade.SpriteList()
        for i in range(pop):
            s = arcade.Sprite(self.texture)
            s.color = BULBS[i % len(BULBS)]
            self.sprites.append(s)
            self.shades.append(arcade.Sprite(self.shade_texture))
        self.drives = []
        self.last = []
        self.pos = np.full((pop, 2), WORLD / 2.0)
        self.trails.clear()
        self.garlands.clear()
        self.best = None

    def positions(self) -> np.ndarray:
        return self.pos

    def _drive_to(self, e) -> None:
        x, y = e.x.astype(np.float64) * WORLD, e.y.astype(np.float64) * WORLD
        files = [None if f == mftview.NONE else int(f) for f in e.file.tolist()]
        if len(self.drives) != len(files):          # first epoch: the lights appear in place
            self.drives = [Drive(x[i], y[i]) for i in range(len(files))]
            self.last = [(x[i], y[i], files[i]) for i in range(len(files))]
            return
        router = self.city.model.router
        routes = []
        for i, d in enumerate(self.drives):
            ax, ay, fa = self.last[i]
            route = router.route(ax, ay, fa, x[i], y[i], files[i])
            d.extend(route)
            routes.append(route)
            self.last[i] = (x[i], y[i], files[i])
        self.trails.append(routes)
        self._rebuild_garlands()
        for listener in self.route_listeners:
            listener(routes)

    def _rebuild_garlands(self) -> None:
        """One GPU upload per epoch: older routes fainter and thinner."""
        rows = []
        hist = list(self.trails)
        for age, routes in enumerate(hist):
            fresh = (age + 1) / len(hist)          # 1 = newest routes
            segs = [np.concatenate([r[:-1], r[1:]], axis=1) for r in routes if len(r) > 1]
            if segs:
                seg = np.concatenate(segs)
                rows.append(SegmentBatch.pack(seg, (1.0, 0.9, 0.63, (40 + 200 * fresh) / 255),
                                              (TRAIL_HOUSES * self.unit * (0.35 + 0.65 * fresh), 0.0)))
        self.garlands.replace(np.concatenate(rows) if rows else np.zeros((0, SegmentBatch.STRIDE), np.float32))

    def update(self, dt: float, state: State, epochs: list) -> None:
        if not len(self.sprites):
            return
        for e in epochs:
            self._drive_to(e)
            ok = e.file != mftview.NONE
            self.fitness = np.where(ok, e.fitness, -np.inf)
            self.best = int(np.argmax(self.fitness)) if ok.any() else None
        if not self.drives:
            return
        for d in self.drives:
            d.advance(dt)
        self.pos = np.array([d.position() for d in self.drives])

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
        if not len(self.sprites) or not self.drives:
            return
        z = max(self.view.zoom, 1e-9)
        if self.view.show_trails:
            self.garlands.render(z, px_range=TRAIL_PX)
        self.shades.draw()
        self.sprites.draw(blend_function=self.ctx.BLEND_ADDITIVE)
        if self.best is not None and self.best < len(self.pos):
            x, y = self.pos[self.best]
            r = self.bulb_px() * STAR_OF_BULB / z
            arcade.draw_polygon_filled(star_points(x, y, r, r * 0.45, self.view.time * 0.8), STAR_GOLD)
            arcade.draw_polygon_outline(star_points(x, y, r, r * 0.45, self.view.time * 0.8), (255, 250, 220), 1.5 / z)

    def nearest(self, wx: float, wy: float, max_px: float | None = None) -> int | None:
        """The individual closest to a world point, if within `max_px` screen pixels (default:
        the bulb's radius)."""
        if not len(self.sprites) or not len(self.pos):
            return None
        max_px = self.bulb_px() * 0.4 if max_px is None else max_px
        d = np.hypot(self.pos[:, 0] - wx, self.pos[:, 1] - wy) * self.view.zoom
        i = int(np.argmin(d))
        return i if d[i] <= max_px else None
