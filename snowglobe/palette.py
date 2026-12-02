"""Christmas colours for the town: every top-level directory is a district with its own colour;
files vary slightly around it so neighbouring houses are distinguishable."""

from __future__ import annotations

import numpy as np

import mftview

PALETTE = np.array([
    (0.72, 0.10, 0.12),  # deep red
    (0.07, 0.42, 0.22),  # pine green
    (0.86, 0.64, 0.14),  # gold
    (0.52, 0.72, 0.88),  # ice blue
    (0.93, 0.88, 0.78),  # cream
    (0.55, 0.06, 0.26),  # berry
    (0.02, 0.45, 0.45),  # evergreen teal
    (0.76, 0.40, 0.18),  # copper
], dtype=np.float32)

SKY = (10, 14, 34)          # night sky
STAR_GOLD = (255, 214, 92)
BULBS = [(255, 70, 70), (80, 230, 110), (255, 200, 60), (90, 160, 255), (255, 120, 220)]


MIN_DISTRICTS = 4      # colour at the first depth that has this many sizeable directories
SIZEABLE_SHARE = 0.02  # "sizeable" = at least 2 % of the total size


def district_depth(layout: mftview.Layout) -> int:
    """The shallowest depth with at least MIN_DISTRICTS sizeable directories. On a system drive
    that's 1 (Users, Windows, …); on a volume where everything is under one folder it's deeper."""
    depth = np.asarray(layout.depth, dtype=np.int64)
    flags = np.asarray(layout.flags)
    dirs = ((flags & mftview.FLAG_IN_LAYOUT) != 0) & ((flags & mftview.FLAG_DIR) != 0)
    size = np.asarray(layout.size, dtype=np.float64)
    total = max(size[int(layout.root)], 1.0)
    max_depth = int(depth[dirs].max()) if dirs.any() else 1
    for d in range(1, max_depth + 1):
        if np.count_nonzero(dirs & (depth == d) & (size >= SIZEABLE_SHARE * total)) >= MIN_DISTRICTS:
            return d
    return 1


def districts(layout: mftview.Layout, level: int | None = None) -> np.ndarray:
    """The district (ancestor at depth `level`, default `district_depth`) of every record;
    records shallower than `level` are their own district; -1 for the root and unused slots."""
    n = int(layout.n)
    level = district_depth(layout) if level is None else level
    depth = np.asarray(layout.depth, dtype=np.int64)
    parent = np.asarray(layout.parent, dtype=np.int64)
    in_layout = (np.asarray(layout.flags) & mftview.FLAG_IN_LAYOUT) != 0
    anc = np.arange(n, dtype=np.int64)
    active = np.flatnonzero(in_layout & (depth > level))
    while active.size:  # one step up per iteration, for all records at once
        anc[active] = parent[anc[active]]
        active = active[depth[anc[active]] > level]
    anc[~in_layout | (depth == 0)] = -1
    return anc


def colors(layout: mftview.Layout) -> np.ndarray:
    """RGB in [0,1], float32[n, 3]. Districts get palette colours in order of size (largest
    first); files get a per-record brightness jitter; directories are darker (district ground)."""
    n = int(layout.n)
    anc = districts(layout)
    tops = np.unique(anc[anc >= 0])
    size = np.asarray(layout.size)
    rank = np.empty(n, dtype=np.int64)
    rank[tops[np.argsort(-size[tops].astype(np.float64), kind="stable")]] = np.arange(tops.size)
    idx = np.where(anc >= 0, rank[np.maximum(anc, 0)] % len(PALETTE), 0)
    rgb = PALETTE[idx].copy()

    rec = np.arange(n, dtype=np.uint64)
    jitter = ((rec * np.uint64(2654435761)) % np.uint64(1000)).astype(np.float32) / 1000.0
    rgb *= (0.78 + 0.34 * jitter)[:, None]
    is_dir = (np.asarray(layout.flags) & mftview.FLAG_DIR) != 0
    rgb[is_dir] *= 0.35
    return np.clip(rgb, 0.0, 1.0).astype(np.float32)
