"""The street map hidden in the treemap: no drawing here, only numbers (testable without a window).

- **Roads** are the gaps between directories. Every record is shrunk a little inside its parent
  (`inset_rects`), so siblings at depth d are separated by a road of width 2·half_width(d):
  avenues between top-level folders, streets between their subfolders, alleys between houses.
- **Road segments** (`road_segments`) are the centre lines of the shallow roads: edges of
  records at depth <= SEGMENT_DEPTH that aren't on their parent's border. Lamps, traffic, centre
  lines and street signs sit on them.
- **Routes** (`Router.route`) lead a light from one file to another along the roads: out of its
  house onto the alley, up through the streets of its folders to the folder it shares with the
  target, across, and down the same way to the target.

All coordinates are world units (the layout's unit square times WORLD).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

import mftview

from .layers import WORLD
from .palette import district_depth

SEGMENT_DEPTH = 3          # road segments for avenues (1), streets (2) and side streets (3)
NARROWING = 0.55           # each level's road is this much narrower than its parent's
FILE_INSET_MAX = 0.08      # a house loses at most this share of its side to the alley
DIR_INSET_MAX = 0.05       # a folder at most this share to its street (it compounds with depth)


def typical_house(layout) -> float:
    """Side (world units) a house would have if every file of the layout had the same area."""
    flags = np.asarray(layout.flags)
    files = ((flags & mftview.FLAG_IN_LAYOUT) != 0) & ((flags & mftview.FLAG_DIR) == 0)
    return WORLD / math.sqrt(max(int(files.sum()), 1))


def avenue_half_width(unit: float) -> float:
    """Half the avenue width: about 2-3 houses on a big disk, but never more than ~0.35 % of the
    town, so a disk with a few big houses doesn't turn into a parking lot."""
    return min(max(2.5 * unit, 1.5), 3.5)


def road_level(depth, base: int = 1):
    """1 = avenue, 2 = street, ... Counted from the district depth `base` (see
    palette.district_depth): on a disk where everything sits in one folder, the avenues run
    between its districts, not around the one folder."""
    return np.maximum(np.asarray(depth, dtype=np.int64) - base + 1, 1)


def half_width(level, m1: float):
    """Half road width around records of road `level` (1 = avenue)."""
    return m1 * NARROWING ** (np.maximum(np.asarray(level, dtype=np.float64), 1.0) - 1.0)


@dataclass
class Rects:
    x0: np.ndarray
    y0: np.ndarray
    x1: np.ndarray
    y1: np.ndarray

    @classmethod
    def of(cls, layout) -> "Rects":
        x0 = np.asarray(layout.x, dtype=np.float64) * WORLD
        y0 = np.asarray(layout.y, dtype=np.float64) * WORLD
        return cls(x0, y0, x0 + np.asarray(layout.w, dtype=np.float64) * WORLD,
                   y0 + np.asarray(layout.h, dtype=np.float64) * WORLD)


def inset_rects(layout, m1: float, base: int = 1) -> Rects:
    """The drawn rectangle of every record: its treemap rectangle shrunk by its road's half
    width, and clipped to its parent's drawn rectangle (so deeper roads never cut into wider
    ones). Computed level by level, parents first."""
    r = Rects.of(layout)
    flags = np.asarray(layout.flags)
    depth = np.asarray(layout.depth, dtype=np.int64)
    parent = np.asarray(layout.parent, dtype=np.int64)
    is_dir = (flags & mftview.FLAG_DIR) != 0
    used = ((flags & mftview.FLAG_IN_LAYOUT) != 0) & (r.x1 > r.x0) & (r.y1 > r.y0)

    side = np.minimum(r.x1 - r.x0, r.y1 - r.y0)
    m = np.minimum(half_width(road_level(depth, base), m1), np.where(is_dir, DIR_INSET_MAX, FILE_INSET_MAX) * side)
    m[depth == 0] = 0.0
    out = Rects(r.x0 + m, r.y0 + m, r.x1 - m, r.y1 - m)
    for d in range(1, int(depth[used].max(initial=0)) + 1):
        sel = np.flatnonzero(used & (depth == d))
        p = parent[sel]
        ok = p != mftview.NONE
        sel, p = sel[ok], p[ok]
        out.x0[sel] = np.maximum(out.x0[sel], out.x0[p])
        out.y0[sel] = np.maximum(out.y0[sel], out.y0[p])
        out.x1[sel] = np.minimum(out.x1[sel], out.x1[p])
        out.y1[sel] = np.minimum(out.y1[sel], out.y1[p])
    out.x1 = np.maximum(out.x1, out.x0)  # a clipped-away record is drawn empty, not inverted
    out.y1 = np.maximum(out.y1, out.y0)
    return out


@dataclass
class Segments:
    """Axis-aligned road centre lines. `level`: 1 = avenue, 2 = street, 3 = side street.
    `owner`: the record whose edge the segment is (its folder name labels the street)."""

    x0: np.ndarray
    y0: np.ndarray
    x1: np.ndarray
    y1: np.ndarray
    level: np.ndarray
    owner: np.ndarray

    def __len__(self) -> int:
        return int(self.x0.size)

    def length(self) -> np.ndarray:
        return np.abs(self.x1 - self.x0) + np.abs(self.y1 - self.y0)

    def select(self, mask) -> "Segments":
        return Segments(self.x0[mask], self.y0[mask], self.x1[mask], self.y1[mask], self.level[mask], self.owner[mask])


def road_segments(layout, base: int = 1, levels: int = SEGMENT_DEPTH) -> Segments:
    """Centre lines of the roads between siblings of road level 1..levels. A shared edge of two
    siblings would appear twice; collinear overlapping pieces are merged."""
    max_depth = base - 1 + levels
    r = Rects.of(layout)
    flags = np.asarray(layout.flags)
    depth = np.asarray(layout.depth, dtype=np.int64)
    parent = np.asarray(layout.parent, dtype=np.int64)
    used = ((flags & mftview.FLAG_IN_LAYOUT) != 0) & (r.x1 > r.x0) & (r.y1 > r.y0)
    rec = np.flatnonzero(used & (depth >= 1) & (depth <= max_depth) & (parent != mftview.NONE))
    p = parent[rec]
    eps = 1e-6 * WORLD

    pieces = []  # (vertical, coordinate, lo, hi, level, owner)
    for vertical, coord, lo, hi, border in (
        (True, r.x0[rec], r.y0[rec], r.y1[rec], r.x0[p]),
        (True, r.x1[rec], r.y0[rec], r.y1[rec], r.x1[p]),
        (False, r.y0[rec], r.x0[rec], r.x1[rec], r.y0[p]),
        (False, r.y1[rec], r.x0[rec], r.x1[rec], r.y1[p]),
    ):
        inner = np.abs(coord - border) > eps   # an edge on the parent's border is the parent's road
        pieces.append((np.full(inner.sum(), vertical), coord[inner], lo[inner], hi[inner],
                       road_level(depth[rec][inner], base), rec[inner]))
    vert, coord, lo, hi, level, owner = (np.concatenate(c) for c in zip(*pieces))

    # Merge collinear overlaps: sort by (orientation, level, line, start) and sweep.
    key = np.round(coord / eps).astype(np.int64)
    order = np.lexsort((lo, key, level, vert))
    out = []
    cur = None
    for i in order.tolist():
        k = (bool(vert[i]), int(level[i]), int(key[i]))
        if cur is not None and cur[0] == k and lo[i] <= cur[3] + eps:
            cur[3] = max(cur[3], float(hi[i]))
            continue
        if cur is not None:
            out.append(cur)
        cur = [k, float(coord[i]), float(lo[i]), float(hi[i]), int(owner[i])]
    if cur is not None:
        out.append(cur)

    n = len(out)
    x0, y0, x1, y1 = (np.empty(n) for _ in range(4))
    lev, own = np.empty(n, dtype=np.int64), np.empty(n, dtype=np.int64)
    for j, ((v, lv, _), c, a, b, o) in enumerate(out):
        if v:
            x0[j], x1[j], y0[j], y1[j] = c, c, a, b
        else:
            x0[j], x1[j], y0[j], y1[j] = a, b, c, c
        lev[j], own[j] = lv, o
    return Segments(x0, y0, x1, y1, lev, own)


def town_square(seg: Segments) -> tuple[float, float]:
    """The avenue crossing closest to the town centre: where the Christmas tree stands."""
    av = seg.select(seg.level == 1)
    if not len(av):
        return WORLD / 2, WORLD / 2
    c = WORLD / 2
    pts = np.concatenate([np.stack([av.x0, av.y0], 1), np.stack([av.x1, av.y1], 1)])
    # A crossing: an avenue's end on another avenue, away from the town's edge.
    eps = 1e-6 * WORLD
    on = ((np.abs(pts[:, :1] - av.x0) < eps) & (np.abs(av.x0 - av.x1) < eps)
          & (pts[:, 1:] >= av.y0.clip(max=av.y1) - eps) & (pts[:, 1:] <= np.maximum(av.y0, av.y1) + eps)) | \
         ((np.abs(pts[:, 1:] - av.y0) < eps) & (np.abs(av.y0 - av.y1) < eps)
          & (pts[:, :1] >= np.minimum(av.x0, av.x1) - eps) & (pts[:, :1] <= np.maximum(av.x0, av.x1) + eps))
    crossing = (on.sum(axis=1) >= 2) & np.all((pts > 0.1 * WORLD) & (pts < 0.9 * WORLD), axis=1)
    if crossing.any():
        pts = pts[crossing]
        x, y = pts[int(np.argmin(np.hypot(pts[:, 0] - c, pts[:, 1] - c)))]
        return float(x), float(y)
    # No crossing: the point on an avenue nearest the centre.
    px = np.clip(c, np.minimum(av.x0, av.x1), np.maximum(av.x0, av.x1))
    py = np.clip(c, np.minimum(av.y0, av.y1), np.maximum(av.y0, av.y1))
    i = int(np.argmin(np.hypot(px - c, py - c)))
    return float(px[i]), float(py[i])


class Router:
    """Routes along the roads between two points of the town (see the module docstring)."""

    def __init__(self, layout):
        r = Rects.of(layout)
        # plain lists: a route touches ~20 records, and list indexing beats numpy scalars
        self.x0, self.y0, self.x1, self.y1 = r.x0.tolist(), r.y0.tolist(), r.x1.tolist(), r.y1.tolist()
        self.parent = np.asarray(layout.parent, dtype=np.int64).tolist()
        self.depth = np.asarray(layout.depth, dtype=np.int64).tolist()
        self.n = len(self.parent)
        flags = np.asarray(layout.flags)
        # Only real houses are routed: the run may report any index (the selftest does), and
        # unused slots, folders or the root have no street to walk up.
        house = ((flags & mftview.FLAG_IN_LAYOUT) != 0) & ((flags & mftview.FLAG_DIR) == 0)             & (np.asarray(layout.parent, dtype=np.int64) != mftview.NONE)
        self.house = house.tolist()

    def _valid(self, f) -> bool:
        return f is not None and 0 <= f < self.n and self.house[f]

    def common(self, a: int, b: int) -> int:
        """The lowest folder containing both records."""
        p, d = self.parent, self.depth
        a, b = p[a], p[b]  # start at the folders: two files of one folder share their folder
        while d[a] > d[b]:
            a = p[a]
        while d[b] > d[a]:
            b = p[b]
        while a != b:
            a, b = p[a], p[b]
        return a

    def climb(self, x: float, y: float, f: int, stop: int) -> tuple[list[tuple[float, float]], bool]:
        """From (x, y) in record `f` out to the road around each enclosing record up to (not
        including) `stop`: every step goes straight to the nearest edge. Returns the points and
        whether the last step ended on a vertical edge."""
        pts, vertical = [], False
        node = f
        while node != stop and node is not None and node >= 0:
            x0, y0, x1, y1 = self.x0[node], self.y0[node], self.x1[node], self.y1[node]
            d = (x - x0, x1 - x, y - y0, y1 - y)
            k = min(range(4), key=d.__getitem__)
            if k == 0:
                x, vertical = x0, True
            elif k == 1:
                x, vertical = x1, True
            elif k == 2:
                y, vertical = y0, False
            else:
                y, vertical = y1, False
            if not pts or pts[-1] != (x, y):
                pts.append((x, y))
            p = self.parent[node]
            node = p if p != mftview.NONE else None
        return pts, vertical

    def route(self, ax: float, ay: float, fa, bx: float, by: float, fb) -> np.ndarray:
        """Polyline (k, 2) from A (in file fa) to B (in file fb). Unknown files: a straight line."""
        if not (self._valid(fa) and self._valid(fb)) or fa == fb:
            return np.array([(ax, ay), (bx, by)], dtype=np.float64)
        top = self.common(fa, fb)
        up, up_vertical = self.climb(ax, ay, fa, top)
        down, _ = self.climb(bx, by, fb, top)
        a = up[-1] if up else (ax, ay)
        b = down[-1] if down else (bx, by)
        # Across the shared folder: first along the road we stand on, then turn once.
        corner = (a[0], b[1]) if up_vertical else (b[0], a[1])
        pts = [(ax, ay), *up, corner, *reversed(down), (bx, by)]
        clean = [pts[0]]
        for q in pts[1:]:
            if q != clean[-1]:
                clean.append(q)
        if len(clean) == 1:
            clean.append(clean[0])
        return np.array(clean, dtype=np.float64)


def point_along(path: np.ndarray, cum: np.ndarray, s: float) -> tuple[float, float]:
    """The point at arc length `s` of a polyline with cumulative lengths `cum`."""
    if s <= 0 or cum[-1] <= 0:
        return float(path[0, 0]), float(path[0, 1])
    if s >= cum[-1]:
        return float(path[-1, 0]), float(path[-1, 1])
    i = int(np.searchsorted(cum, s, side="right")) - 1
    t = (s - cum[i]) / max(cum[i + 1] - cum[i], 1e-12)
    p = path[i] + (path[i + 1] - path[i]) * t
    return float(p[0]), float(p[1])


def cumulative(path: np.ndarray) -> np.ndarray:
    seg = np.hypot(*(np.diff(path, axis=0).T)) if len(path) > 1 else np.zeros(0)
    return np.concatenate([[0.0], np.cumsum(seg)])


@dataclass
class City:
    """Everything the city layers share, built once per run."""

    unit: float            # typical house side
    m1: float              # avenue half width
    base: int              # district depth: records at this depth are lined by avenues
    drawn: Rects           # inset rectangles (what the town draws)
    segments: Segments
    square: tuple[float, float]
    router: Router

    @classmethod
    def build(cls, layout) -> "City":
        unit = typical_house(layout)
        m1 = avenue_half_width(unit)
        base = district_depth(layout)
        seg = road_segments(layout, base)
        return cls(unit, m1, base, inset_rects(layout, m1, base), seg, town_square(seg), Router(layout))

    def road_width(self, level) -> np.ndarray:
        return 2.0 * half_width(level, self.m1)
