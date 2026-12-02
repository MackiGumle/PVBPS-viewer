"""City life on the streets of `roads.City`: road markings, tyre tracks of the lights' routes,
street lamps, traffic, chimney smoke, the Christmas tree on the town square and street signs.

Every class is an independent Layer; app.py decides which ones are in the town. Detail appears
with zoom, like the houses' windows: everything here fades in once it's a few pixels big."""

from __future__ import annotations

import math

import arcade
import numpy as np

import mftview

from .glow import glow_texture, on_screen, soft_disc, star_points
from .layers import Layer, View
from .palette import BULBS, STAR_GOLD
from .roads import Rects, half_width
from .segments import SegmentBatch
from .source import Run, State


def fade(px: float, lo: float, hi: float) -> float:
    """0 below `lo` pixels, 1 above `hi`, smooth in between."""
    t = min(max((px - lo) / max(hi - lo, 1e-9), 0.0), 1.0)
    return t * t * (3 - 2 * t)


# ---- line work ------------------------------------------------------------------------------
class MarkingsLayer(Layer):
    """Dashed centre lines on the avenues and streets."""

    COLOR = (0.98, 0.86, 0.45, 0.85)

    def __init__(self, ctx, view: View, city):
        self.ctx, self.view, self.city = ctx, view, city
        self.batch: SegmentBatch | None = None

    def on_run(self, run: Run) -> None:
        seg = self.city.model.segments
        seg = seg.select(seg.level <= 2)
        hw = half_width(seg.level, self.city.model.m1)
        rows = SegmentBatch.pack(np.stack([seg.x0, seg.y0, seg.x1, seg.y1], 1), self.COLOR,
                                 np.stack([0.16 * hw, 3.0 * hw], 1))
        self.batch = SegmentBatch(self.ctx, max(len(rows), 1))
        if len(rows):
            self.batch.append(rows)

    def draw_world(self) -> None:
        if self.batch:
            # a dash is ~16 % of the half width: shown once the road is ~12 px wide
            self.batch.render(self.view.zoom, px_range=(1.0, 3.0), alpha=1.0, fade_px=1.0)


class TracksLayer(Layer):
    """Tyre tracks in the snow: every route a light drove leaves a faint dark line, so the
    streets the swarm searched most get worn in. Keeps the newest CAPACITY segments."""

    CAPACITY = 200_000
    COLOR = (0.05, 0.06, 0.10, 0.22)

    def __init__(self, ctx, view: View, city, swarm):
        self.ctx, self.view, self.city = ctx, view, city
        self.batch = SegmentBatch(ctx, self.CAPACITY)
        swarm.route_listeners.append(self.add)

    def on_run(self, run: Run) -> None:
        self.batch.clear()

    def add(self, routes: list[np.ndarray]) -> None:
        segs = [np.concatenate([r[:-1], r[1:]], axis=1) for r in routes if len(r) > 1]
        if not segs:
            return
        seg = np.concatenate(segs)
        width = 0.5 * half_width(2, self.city.model.m1)
        self.batch.append(SegmentBatch.pack(seg, self.COLOR, (width, 0.0)))

    def draw_world(self) -> None:
        self.batch.render(self.view.zoom, px_range=(1.0, 4.0), alpha=1.0)


# ---- lamps and traffic ----------------------------------------------------------------------
def along(seg, s: np.ndarray, which: np.ndarray, side: np.ndarray, offset: np.ndarray):
    """Points at arc length `s` on segments `which`, moved `offset` to the left (`side` = +1)
    or right (-1) of the segment's direction."""
    x0, y0, x1, y1 = seg.x0[which], seg.y0[which], seg.x1[which], seg.y1[which]
    length = np.maximum(np.abs(x1 - x0) + np.abs(y1 - y0), 1e-9)
    dx, dy = (x1 - x0) / length, (y1 - y0) / length
    return x0 + dx * s - dy * offset * side, y0 + dy * s + dx * offset * side


class LampsLayer(Layer):
    """Warm street lamps along both sides of the avenues and streets."""

    SPACING = 12.0      # lamp every SPACING half-widths of the road
    COLOR = (255, 205, 130)

    def __init__(self, ctx, view: View, city):
        self.ctx, self.view, self.city = ctx, view, city
        self.texture = glow_texture()
        self.levels: list[tuple[float, arcade.SpriteList]] = []   # (spacing, lamps)

    def on_run(self, run: Run) -> None:
        model = self.city.model
        seg = model.segments
        self.levels = []
        for level in (1, 2):
            hw = float(half_width(level, model.m1))
            spacing = self.SPACING * hw
            which, s, side = [], [], []
            for i in np.flatnonzero(seg.level == level).tolist():
                n = int(seg.length()[i] // spacing)
                for k in range(n):
                    which.append(i)
                    s.append((k + 0.5) * spacing)
                    side.append(1 if k % 2 == 0 else -1)
            sprites = arcade.SpriteList()
            if which:
                w = np.array(which)
                x, y = along(seg, np.array(s), w, np.array(side), np.full(len(w), 0.75 * hw))
                for xi, yi in zip(x.tolist(), y.tolist()):
                    sp = arcade.Sprite(self.texture, scale=2.6 * hw / self.texture.width)
                    sp.position = (xi, yi)
                    sp.color = self.COLOR
                    sprites.append(sp)
            self.levels.append((spacing, sprites))

    def draw_world(self) -> None:
        for spacing, sprites in self.levels:
            a = fade(spacing * self.view.zoom, 14.0, 30.0)
            if a > 0 and len(sprites):
                sprites.alpha_normalized = a
                sprites.draw(blend_function=self.ctx.BLEND_ADDITIVE)


class TrafficLayer(Layer):
    """Cars driving the avenues and streets at night: white headlights ahead, red tail lights
    behind, on the right-hand lane. New cars prefer the streets near the swarm, so traffic is
    busiest where the search is."""

    CARS = 48
    PAINT = [(150, 30, 35), (35, 60, 120), (200, 200, 205), (40, 90, 55), (30, 30, 36), (170, 120, 40)]
    NEAR_SWARM = 0.6     # share of new cars placed next to a light
    SPEED = 6.0          # half-widths per second

    def __init__(self, ctx, view: View, city, swarm, seed: int = 3):
        self.ctx, self.view, self.city, self.swarm = ctx, view, city, swarm
        self.rng = np.random.default_rng(seed)
        self.texture = glow_texture()
        self.front = arcade.SpriteList()
        self.back = arcade.SpriteList()
        self.bodies = arcade.SpriteList()
        self.seg = None

    def on_run(self, run: Run) -> None:
        model = self.city.model
        seg = model.segments
        hw = half_width(seg.level, model.m1)
        self.seg = seg.select((seg.level <= 2) & (seg.length() >= 8 * hw))
        self.hw = half_width(self.seg.level, model.m1)
        self.mid = np.stack([(self.seg.x0 + self.seg.x1) / 2, (self.seg.y0 + self.seg.y1) / 2], 1)
        n = self.CARS if len(self.seg) else 0
        self.which = np.zeros(n, dtype=np.int64)
        self.s = np.zeros(n)
        self.dir = np.ones(n)
        self.front, self.back, self.bodies = arcade.SpriteList(), arcade.SpriteList(), arcade.SpriteList()
        for k in range(n):
            f, b = arcade.Sprite(self.texture), arcade.Sprite(self.texture)
            f.color, b.color = (255, 245, 215), (255, 50, 40)
            self.front.append(f)
            self.back.append(b)
            body = arcade.SpriteSolidColor(16, 8, color=self.PAINT[k % len(self.PAINT)])
            self.bodies.append(body)
        for i in range(n):
            self._spawn(i, anywhere=True)

    def _spawn(self, i: int, anywhere: bool = False) -> None:
        length = self.seg.length()
        pos = self.swarm.positions()
        if len(pos) and self.rng.random() < self.NEAR_SWARM:
            p = pos[self.rng.integers(len(pos))]
            j = int(np.argmin(np.hypot(self.mid[:, 0] - p[0], self.mid[:, 1] - p[1])))
        else:
            j = int(self.rng.choice(len(length), p=length / length.sum()))
        self.which[i] = j
        self.dir[i] = 1.0 if self.rng.random() < 0.5 else -1.0
        self.s[i] = self.rng.uniform(0, length[j]) if anywhere else 0.0

    def update(self, dt: float, state: State, epochs: list) -> None:
        if self.seg is None or not len(self.which):
            return
        length = self.seg.length()[self.which]
        self.s += self.SPEED * self.hw[self.which] * dt
        for i in np.flatnonzero(self.s >= length).tolist():
            self._spawn(i)
        length = self.seg.length()[self.which]
        hw = self.hw[self.which]
        # along the segment in its own direction (dir +1) or against it (dir -1)
        s = np.where(self.dir > 0, self.s, length - self.s)
        car = 1.5 * hw
        lane = 0.45 * hw
        fx, fy = along(self.seg, s + self.dir * car / 2, self.which, -self.dir, lane)
        bx, by = along(self.seg, s - self.dir * car / 2, self.which, -self.dir, lane)
        horizontal = np.abs(self.seg.x1 - self.seg.x0)[self.which] > 0
        # fade in and out at the ends of the segment, so cars don't pop
        a = np.clip(np.minimum(self.s, length - self.s) / np.maximum(2 * car, 1e-9), 0, 1)
        scale = (0.9 * hw / self.texture.width).tolist()
        for i, (f, b, body) in enumerate(zip(self.front, self.back, self.bodies)):
            f.position, b.position = (float(fx[i]), float(fy[i])), (float(bx[i]), float(by[i]))
            f.scale, b.scale = scale[i], scale[i] * 0.7
            f.alpha = b.alpha = body.alpha = int(255 * a[i])
            body.position = (float(fx[i] + bx[i]) / 2, float(fy[i] + by[i]) / 2)
            long, short = float(car[i]), float(0.6 * hw[i])
            body.width, body.height = (long, short) if horizontal[i] else (short, long)

    def draw_world(self) -> None:
        if self.seg is None or not len(self.front):
            return
        a = fade(2 * float(half_width(1, self.city.model.m1)) * self.view.zoom, 6.0, 14.0)
        if a <= 0:
            return
        self.bodies.alpha_normalized = a
        self.bodies.draw()
        for sprites in (self.back, self.front):
            sprites.alpha_normalized = a
            sprites.draw(blend_function=self.ctx.BLEND_ADDITIVE)


# ---- chimney smoke ------------------------------------------------------------------------
class SmokeLayer(Layer):
    """Smoke from the chimneys of houses the swarm visited recently; it thins out as the visit
    gets older. Only houses big enough on screen to show it emit."""

    POOL = 500
    RECENT = 8.0         # seconds a visited house keeps smoking
    RATE = 2.0           # puffs per second, fresh visit
    LIFE = 2.6           # seconds per puff
    MIN_PX = 12.0        # houses smaller than this on screen don't smoke

    def __init__(self, ctx, view: View, city, seed: int = 5):
        self.ctx, self.view, self.city = ctx, view, city
        self.rng = np.random.default_rng(seed)
        self.texture = soft_disc((205, 212, 228), 0.7, 1.2, "smoke")
        self.sprites = arcade.SpriteList()
        for _ in range(self.POOL):
            sp = arcade.Sprite(self.texture)
            sp.alpha = 0
            self.sprites.append(sp)
        self.recent: dict[int, float] = {}   # house -> time of its latest visit
        self.emit: dict[int, float] = {}     # house -> fractional puffs owed
        self.age = np.full(self.POOL, np.inf)
        self.x = np.zeros(self.POOL)
        self.y = np.zeros(self.POOL)
        self.size = np.zeros(self.POOL)      # world units at birth
        self.rise = np.zeros(self.POOL)      # world units per second
        self.n = 0

    def on_run(self, run: Run) -> None:
        self.recent.clear()
        self.emit.clear()
        self.age[:] = np.inf
        self.n = int(run.layout.n)

    def update(self, dt: float, state: State, epochs: list) -> None:
        model = self.city.model
        if model is None:
            return
        t = self.view.time
        for e in epochs:
            for f in e.file.tolist():
                if f != mftview.NONE and f < self.n:
                    self.recent[f] = t
        if len(self.recent) > 300:   # keep the newest
            for f, _ in sorted(self.recent.items(), key=lambda kv: kv[1])[:len(self.recent) - 300]:
                del self.recent[f]
                self.emit.pop(f, None)

        r, z = model.drawn, max(self.view.zoom, 1e-9)
        for f, seen in list(self.recent.items()):
            age = t - seen
            if age > self.RECENT:
                del self.recent[f]
                self.emit.pop(f, None)
                continue
            w, h = r.x1[f] - r.x0[f], r.y1[f] - r.y0[f]
            if min(w, h) * z < self.MIN_PX:
                continue
            owed = self.emit.get(f, self.rng.random()) + self.RATE * (1 - age / self.RECENT) * dt
            while owed >= 1.0:
                owed -= 1.0
                self._puff(r.x0[f] + 0.72 * w, r.y1[f], min(w, h))
            self.emit[f] = owed

        self.age += dt
        live = self.age < self.LIFE
        self.y[live] += self.rise[live] * dt
        self.x[live] += 0.15 * self.rise[live] * dt * np.sin(t * 0.7 + self.y[live] * 0.05)
        k = np.clip(self.age / self.LIFE, 0, 1)
        scale = self.size * (1 + 1.8 * k) / self.texture.width
        alpha = np.where(live, 255 * (1 - k) * np.minimum(self.age / 0.3, 1), 0).astype(int)
        for i in np.flatnonzero(live | (alpha > 0)).tolist():
            sp = self.sprites[i]
            sp.position = (float(self.x[i]), float(self.y[i]))
            sp.scale = float(scale[i])
            sp.alpha = int(alpha[i])
        for i in np.flatnonzero(~live).tolist():
            if self.sprites[i].alpha:
                self.sprites[i].alpha = 0

    def _puff(self, x: float, y: float, side: float) -> None:
        free = np.flatnonzero(self.age >= self.LIFE)
        if not free.size:
            return
        i = int(free[0])
        self.age[i] = 0.0
        self.x[i] = x + self.rng.normal(0, 0.03 * side)
        self.y[i] = y
        self.size[i] = 0.22 * side
        self.rise[i] = 0.45 * side * self.rng.uniform(0.8, 1.2)

    def draw_world(self) -> None:
        if np.isfinite(self.age).any():
            self.sprites.draw()


# ---- the town square ----------------------------------------------------------------------
class TreeLayer(Layer):
    """A Christmas tree on the town square (the avenue crossing nearest the centre). Its
    baubles glow softly during the run; when the run finishes they blink and the star shines."""

    TREE_PX = (40.0, 220.0)
    ORNAMENTS = [(-0.22, 0.18), (0.2, 0.26), (-0.05, 0.36), (0.12, 0.47), (-0.16, 0.52),
                 (0.06, 0.63), (-0.08, 0.74), (0.24, 0.12), (-0.28, 0.08)]

    def __init__(self, view: View, city):
        self.view, self.city = view, city
        self.state = State.WAITING
        self._shapes = None
        self._key = None

    def update(self, dt: float, state: State, epochs: list) -> None:
        self.state = state

    def _build(self, x: float, y0: float, h: float, done: bool):
        """The tree's polygons as one cached shape list (arcade triangulates polygons on every
        immediate draw call; rebuilt only when the size or the finished state changes)."""
        from arcade.shape_list import ShapeElementList, create_polygon, create_rectangle_filled
        shapes = ShapeElementList()
        shapes.append(create_rectangle_filled(x, y0 + 0.06 * h, 0.1 * h, 0.12 * h, (70, 42, 24)))
        for k, (bottom, half, top) in enumerate(((0.08, 0.36, 0.5), (0.3, 0.28, 0.7), (0.5, 0.2, 0.9))):
            green = (18 + 6 * k, 92 + 14 * k, 48 + 6 * k)
            shapes.append(create_polygon([(x - half * h, y0 + bottom * h), (x + half * h, y0 + bottom * h),
                                          (x, y0 + top * h)], green))
            shapes.append(create_polygon([(x - half * h, y0 + bottom * h), (x + half * h, y0 + bottom * h),
                                          (x + half * 0.8 * h, y0 + (bottom + 0.035) * h),
                                          (x - half * 0.8 * h, y0 + (bottom + 0.035) * h)], (230, 238, 250)))
        star_r = 0.07 * h * (1.25 if done else 1.0)
        shapes.append(create_polygon(star_points(x, y0 + 0.93 * h, star_r, star_r * 0.45, 0.0),
                                     STAR_GOLD if done else (170, 140, 70)))
        return shapes

    def draw_world(self) -> None:
        model = self.city.model
        if model is None:
            return
        z = max(self.view.zoom, 1e-9)
        h = on_screen(14.0 * model.m1, 1.0, z, self.TREE_PX) / z
        x, y = model.square
        y0 = y - 0.35 * h          # the trunk stands on the crossing
        done = self.state == State.FINISHED
        key = (x, y, round(math.log(h), 2), done)
        if key != self._key:
            self._shapes, self._key = self._build(x, y0, h, done), key
        self._shapes.draw()
        t = self.view.time
        for i, (ox, oy) in enumerate(self.ORNAMENTS):
            on = (0.6 + 0.4 * math.sin(t * 5 + i * 2.1)) if done else 0.45
            r, g, b = BULBS[i % len(BULBS)]
            arcade.draw_circle_filled(x + ox * h, y0 + oy * h, 0.028 * h,
                                      (int(r * on), int(g * on), int(b * on)))


# ---- street signs -------------------------------------------------------------------------
class SignsLayer(Layer):
    """Folder names as street signs on the road along each folder's top edge: the districts'
    avenues first, their streets once there's room."""

    MAX_SIGNS = 40
    COLORS = {1: (250, 240, 210), 2: (215, 222, 240)}

    def __init__(self, view: View, city):
        self.view, self.city = view, city
        self.texts: dict[int, arcade.Text] = {}
        self.rec = np.zeros(0, dtype=np.int64)

    def on_run(self, run: Run) -> None:
        model = self.city.model
        lay = run.layout
        flags = np.asarray(lay.flags)
        depth = np.asarray(lay.depth, dtype=np.int64)
        level = depth - model.base + 1
        dirs = ((flags & mftview.FLAG_IN_LAYOUT) != 0) & ((flags & mftview.FLAG_DIR) != 0)
        rec = np.flatnonzero(dirs & (level >= 1) & (level <= 2))
        size = np.asarray(lay.size, dtype=np.float64)[rec]
        self.rec = rec[np.argsort(-size, kind="stable")]           # biggest first
        self.level = level[self.rec]
        self.names = {int(i): lay.name(int(i)) for i in self.rec.tolist()}
        self.texts = {}
        r = Rects.of(lay)          # treemap edges: the road centre lines
        self.cx = ((r.x0 + r.x1) / 2)[self.rec]
        self.top = r.y1[self.rec]
        self.width = (r.x1 - r.x0)[self.rec]
        self.hw = half_width(self.level, model.m1)

    def _text(self, i: int, level: int) -> arcade.Text:
        t = self.texts.get(i)
        if t is None:
            t = arcade.Text(self.names[i], 0, 0, (30, 32, 40), 10 if level == 1 else 9,
                            anchor_x="center", anchor_y="center", bold=level == 1)
            self.texts[i] = t
        return t

    def draw_screen(self) -> None:
        if self.city.model is None or not self.rec.size or self.view.menu_open:
            return
        cam = self.view
        z = cam.zoom
        cx, cy = cam.center
        sx = (self.cx - cx) * z + cam.width / 2
        sy = (self.top - cy) * z + cam.height / 2
        road_px = 2 * self.hw * z
        shown = 0
        for j in np.flatnonzero((road_px >= 5) & (self.width * z >= 60) & (sx > -100) & (sx < cam.width + 100)
                                & (sy > -20) & (sy < cam.height + 20)).tolist():
            i, level = int(self.rec[j]), int(self.level[j])
            t = self._text(i, level)
            if t.content_width + 14 > self.width[j] * z:
                continue
            x, y = float(sx[j]), float(sy[j])
            w, h = t.content_width + 10, t.content_height + 4
            arcade.draw_lrbt_rectangle_filled(x - w / 2, x + w / 2, y - h / 2, y + h / 2, self.COLORS[level])
            arcade.draw_lrbt_rectangle_outline(x - w / 2, x + w / 2, y - h / 2, y + h / 2, (40, 60, 120), 1)
            t.position = (x, y)
            t.draw()
            shown += 1
            if shown >= self.MAX_SIGNS:
                break
