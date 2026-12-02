"""Point -> record lookup on the layout, the same descent as `TreemapSpace::locate` in mft-tree."""

from __future__ import annotations

import numpy as np

import mftview


class Picker:
    def __init__(self, layout: mftview.Layout):
        n = int(layout.n)
        self.root = int(layout.root)
        flags = np.asarray(layout.flags)
        self.is_dir = (flags & mftview.FLAG_DIR) != 0
        # copies, so the picker doesn't pin the layout mapping
        self.x0 = np.array(layout.x, dtype=np.float64)
        self.y0 = np.array(layout.y, dtype=np.float64)
        self.x1 = self.x0 + np.asarray(layout.w, dtype=np.float64)
        self.y1 = self.y0 + np.asarray(layout.h, dtype=np.float64)
        has_area = (np.asarray(layout.w) > 0) & (np.asarray(layout.h) > 0)

        parent = np.asarray(layout.parent, dtype=np.int64)
        child = np.flatnonzero(((flags & mftview.FLAG_IN_LAYOUT) != 0) & (parent != mftview.NONE) & has_area)
        order = np.argsort(parent[child], kind="stable")
        self.kids = child[order]
        self.start = np.searchsorted(parent[self.kids], np.arange(n + 1))

    def locate(self, x: float, y: float) -> int | None:
        """The file at (x, y) in [0,1]^2; points on seams go to the nearest child."""
        cur = self.root
        while self.is_dir[cur]:
            ks = self.kids[self.start[cur]:self.start[cur + 1]]
            if ks.size == 0:
                return None
            dx = np.maximum(np.maximum(self.x0[ks] - x, x - self.x1[ks]), 0.0)
            dy = np.maximum(np.maximum(self.y0[ks] - y, y - self.y1[ks]), 0.0)
            cur = int(ks[np.argmin(dx * dx + dy * dy)])
        return cur
