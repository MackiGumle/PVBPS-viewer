"""The town: every tile of the layout drawn in one instanced call; the per-tile data goes from the
layout's numpy columns straight into GPU buffers (no Python loop over tiles).

Files are houses; folders are the road surface under them. Every tile is drawn shrunk inside
its parent (`roads.inset_rects`), so the folder shows through the gaps as streets."""

from __future__ import annotations

import os

import arcade
import numpy as np
from arcade.gl import BufferDescription

import mftview

from .layers import WORLD, Layer, View
from .palette import colors
from .roads import NARROWING, City
from .source import Run

SHADERS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shaders")


def read_shader(name: str) -> str:
    with open(os.path.join(SHADERS, name), encoding="utf-8") as f:
        return f.read()


class TownLayer(Layer):
    def __init__(self, ctx: arcade.ArcadeContext, view: View, city: "CityLayer"):
        self.ctx = ctx
        self.view = view
        self.city = city
        self.program = ctx.program(vertex_shader=read_shader("town.vert"), fragment_shader=read_shader("town.frag"))
        self.program["world"] = WORLD
        quad = np.array([0, 0, 1, 0, 0, 1, 1, 1], dtype=np.float32)
        self.quad = ctx.buffer(data=quad)
        self.town = None       # (geometry, count) for all tiles
        self.visits_buf = None
        self.instance_of = None  # record -> instance index, -1 if not drawn

    def _geometry(self, records: np.ndarray, rect, rgb, info, visits_buf):
        inst = np.empty(records.size, dtype=[("rect", "f4", 4), ("color", "f4", 3), ("info", "f4", 2)])
        inst["rect"] = rect[records]
        inst["color"] = rgb[records]
        inst["info"] = info[records]
        buf = self.ctx.buffer(data=inst.tobytes())
        geo = self.ctx.geometry([
            BufferDescription(self.quad, "2f", ["in_pos"]),
            BufferDescription(buf, "4f 3f 2f", ["in_rect", "in_color", "in_info"], instanced=True),
            BufferDescription(visits_buf, "1f", ["in_visits"], instanced=True),
        ], mode=self.ctx.TRIANGLE_STRIP)
        return geo, records.size

    def on_run(self, run: Run) -> None:
        lay = run.layout
        n = int(lay.n)
        flags = np.asarray(lay.flags)
        w, h = np.asarray(lay.w), np.asarray(lay.h)
        drawn = ((flags & mftview.FLAG_IN_LAYOUT) != 0) & (w > 0) & (h > 0)
        depth = np.asarray(lay.depth)
        is_dir = (flags & mftview.FLAG_DIR) != 0

        # Parents before children, so houses are painted over their district ground.
        records = np.flatnonzero(drawn)
        records = records[np.argsort(depth[records], kind="stable")]
        self.instance_of = np.full(n, -1, dtype=np.int64)
        self.instance_of[records] = np.arange(records.size)

        r = self.city.model.drawn   # world units -> the shader's layout units
        rect = (np.stack([r.x0, r.y0, r.x1 - r.x0, r.y1 - r.y0], axis=1) / WORLD).astype(np.float32)
        info = np.stack([depth.astype(np.float32), is_dir.astype(np.float32)], axis=1)
        rgb = colors(lay)

        self.visits_buf = self.ctx.buffer(reserve=4 * max(records.size, 1))
        self.visits_buf.write(np.zeros(max(records.size, 1), dtype=np.float32).tobytes())
        self.town = self._geometry(records, rect, rgb, info, self.visits_buf)
        self.program["base"] = float(self.city.model.base - 1)
        self.program["m1"] = float(self.city.model.m1)
        self.program["narrowing"] = NARROWING

    def set_visits(self, records: np.ndarray, counts: np.ndarray) -> None:
        """Updates the window light of changed records (a handful per frame)."""
        if self.instance_of is None:
            return
        inst = self.instance_of[records]
        for i, c in zip(inst[inst >= 0].tolist(), counts[inst >= 0].tolist()):
            self.visits_buf.write(np.float32(c).tobytes(), offset=4 * i)

    def draw_world(self) -> None:
        if self.town is None:
            return
        self.program["time"] = self.view.time
        self.ctx.enable(self.ctx.BLEND)
        geo, count = self.town
        if count:
            geo.render(self.program, instances=count)


class CityLayer(Layer):
    """Builds the street map (`roads.City`) for every run; the city layers read `model`.
    Must come before them in the layer list (on_run walks the list in order)."""

    def __init__(self):
        self.model: City | None = None

    def on_run(self, run: Run) -> None:
        self.model = City.build(run.layout)
