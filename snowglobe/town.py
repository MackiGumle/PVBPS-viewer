"""The town: every tile of the layout drawn in one instanced call; the per-tile data goes from the
layout's numpy columns straight into GPU buffers (no Python loop over tiles)."""

from __future__ import annotations

import os

import arcade
import numpy as np
from arcade.gl import BufferDescription

import mftview

from .layers import WORLD, Layer, View
from .palette import colors
from .source import Run

SHADERS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shaders")
OUTLINE_MAX_DEPTH = 3  # districts drawn with outlines: depth 1..3


def _read(name: str) -> str:
    with open(os.path.join(SHADERS, name), encoding="utf-8") as f:
        return f.read()


class TownLayer(Layer):
    def __init__(self, ctx: arcade.ArcadeContext, view: View):
        self.ctx = ctx
        self.view = view
        self.program = ctx.program(vertex_shader=_read("town.vert"), fragment_shader=_read("town.frag"))
        self.program["world"] = WORLD
        quad = np.array([0, 0, 1, 0, 0, 1, 1, 1], dtype=np.float32)
        self.quad = ctx.buffer(data=quad)
        self.town = None       # (geometry, count) for all tiles
        self.outlines = None   # (geometry, count) for shallow directories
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

        rect = np.stack([np.asarray(lay.x), np.asarray(lay.y), w, h], axis=1).astype(np.float32)
        info = np.stack([depth.astype(np.float32), is_dir.astype(np.float32)], axis=1)
        rgb = colors(lay)

        self.visits_buf = self.ctx.buffer(reserve=4 * max(records.size, 1))
        self.visits_buf.write(np.zeros(max(records.size, 1), dtype=np.float32).tobytes())
        self.town = self._geometry(records, rect, rgb, info, self.visits_buf)

        shallow = records[is_dir[records] & (depth[records] >= 1) & (depth[records] <= OUTLINE_MAX_DEPTH)]
        dummy = self.ctx.buffer(data=np.zeros(max(shallow.size, 1), dtype=np.float32).tobytes())
        self.outlines = self._geometry(shallow, rect, rgb, info, dummy)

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
        for (geo, count), mode in ((self.town, 0), (self.outlines, 1)):
            if count:
                self.program["mode"] = mode
                geo.render(self.program, instances=count)
