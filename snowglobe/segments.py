"""Instanced line segments (shaders/segments.*): road markings, tyre tracks and garlands. One
draw call for any number of segments; widths are in world units with an on-screen clamp."""

from __future__ import annotations

import arcade
import numpy as np
from arcade.gl import BufferDescription

from .town import read_shader


class SegmentBatch:
    """Instanced line segments (shaders/segments.*): a fixed set, or a ring buffer that keeps
    the newest `capacity` segments."""

    STRIDE = 10  # floats per instance: x0 y0 x1 y1, r g b a, width, dash

    def __init__(self, ctx: arcade.ArcadeContext, capacity: int):
        self.ctx = ctx
        self.capacity = max(int(capacity), 1)
        self.program = ctx.program(vertex_shader=read_shader("segments.vert"),
                                   fragment_shader=read_shader("segments.frag"))
        quad = ctx.buffer(data=np.array([0, 0, 1, 0, 0, 1, 1, 1], dtype=np.float32))
        self.buf = ctx.buffer(reserve=4 * self.STRIDE * self.capacity)
        self.geo = ctx.geometry([
            BufferDescription(quad, "2f", ["in_pos"]),
            BufferDescription(self.buf, "4f 4f 2f", ["in_seg", "in_color", "in_style"], instanced=True),
        ], mode=ctx.TRIANGLE_STRIP)
        self.count = 0
        self.head = 0  # next ring slot

    @staticmethod
    def pack(seg: np.ndarray, color, style) -> np.ndarray:
        k = len(seg)
        out = np.empty((k, SegmentBatch.STRIDE), dtype=np.float32)
        out[:, 0:4] = seg
        out[:, 4:8] = color
        out[:, 8:10] = style
        return out

    def clear(self) -> None:
        self.count = self.head = 0

    def replace(self, rows: np.ndarray) -> None:
        """Replaces the whole contents, growing the buffer if needed."""
        if len(rows) > self.capacity:
            self.capacity = 2 * len(rows)
            self.buf.orphan(size=4 * self.STRIDE * self.capacity)
        self.clear()
        if len(rows):
            self.append(rows)

    def append(self, rows: np.ndarray) -> None:
        rows = rows[-self.capacity:]
        k = len(rows)
        first = min(k, self.capacity - self.head)
        self.buf.write(rows[:first].tobytes(), offset=4 * self.STRIDE * self.head)
        if k > first:
            self.buf.write(rows[first:].tobytes(), offset=0)
        self.head = (self.head + k) % self.capacity
        self.count = min(self.count + k, self.capacity)

    def render(self, zoom: float, px_range=(1.0, 4.0), alpha=1.0, fade_px=0.0) -> None:
        if not self.count:
            return
        self.program["zoom"] = zoom
        self.program["px_range"] = px_range
        self.program["alpha"] = alpha
        self.program["fade_px"] = fade_px
        self.ctx.enable(self.ctx.BLEND)
        self.geo.render(self.program, instances=self.count)
