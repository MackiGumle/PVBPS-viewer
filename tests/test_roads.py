"""The street map (snowglobe/roads.py) on an `mft-tree ipc-selftest` layout: 3 folders with 4
files each. Window-free.

    .venv\\Scripts\\python -m unittest discover -s tests
"""

import os
import shutil
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import mftview  # noqa: E402
from snowglobe.layers import WORLD  # noqa: E402
from snowglobe.roads import City, Rects, half_width, inset_rects, road_segments  # noqa: E402
from snowglobe.swarm import Drive  # noqa: E402
from test_core import EXE, selftest  # noqa: E402


@unittest.skipUnless(os.path.exists(EXE), f"build mft-tree first ({EXE})")
class RoadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="snowglobe-roads-")
        selftest(cls.dir, epochs=3)
        cls.layout, cls.live = mftview.open_current(cls.dir)
        flags = np.asarray(cls.layout.flags)
        used = (flags & mftview.FLAG_IN_LAYOUT) != 0
        cls.files = np.flatnonzero(used & ((flags & mftview.FLAG_DIR) == 0))
        cls.dirs = np.flatnonzero(used & ((flags & mftview.FLAG_DIR) != 0) & (np.asarray(cls.layout.depth) == 1))
        cls.city = City.build(cls.layout)

    @classmethod
    def tearDownClass(cls):
        cls.layout.close(), cls.live.close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_houses_stay_inside_their_folder_and_leave_room_for_roads(self):
        r = inset_rects(self.layout, m1=5.0)
        orig = Rects.of(self.layout)
        parent = np.asarray(self.layout.parent, dtype=np.int64)
        for i in np.concatenate([self.files, self.dirs]).tolist():
            p = parent[i]
            self.assertGreaterEqual(r.x0[i], r.x0[p] - 1e-9)
            self.assertLessEqual(r.x1[i], r.x1[p] + 1e-9)
            self.assertGreaterEqual(r.y0[i], r.y0[p] - 1e-9)
            self.assertLessEqual(r.y1[i], r.y1[p] + 1e-9)
            self.assertLess(r.x1[i] - r.x0[i], orig.x1[i] - orig.x0[i])   # shrunk: a road around it
            self.assertGreater(r.x1[i] - r.x0[i], 0.5 * (orig.x1[i] - orig.x0[i]))  # but still a house
        # the three folders are separated by a full avenue
        a, b = (self.dirs[0], self.dirs[1])
        gap = max(r.x0[b] - r.x1[a], r.x0[a] - r.x1[b], r.y0[b] - r.y1[a], r.y0[a] - r.y1[b])
        self.assertAlmostEqual(gap, 2 * 5.0, delta=1e-6)

    def test_road_segments_run_between_siblings_not_along_the_town_edge(self):
        seg = road_segments(self.layout)
        self.assertGreater(len(seg), 0)
        self.assertEqual(set(seg.level.tolist()) - {1, 2}, set())
        self.assertEqual(int((seg.level == 1).sum()), 2)   # 3 folders side by side: 2 avenues
        for x0, y0, x1, y1 in zip(seg.x0, seg.y0, seg.x1, seg.y1):
            self.assertTrue(x0 == x1 or y0 == y1)          # axis-aligned
            on_edge = (x0 == x1 and x0 in (0.0, WORLD)) or (y0 == y1 and y0 in (0.0, WORLD))
            self.assertFalse(on_edge)
        x, y = self.city.square
        self.assertTrue(0 < x < WORLD and 0 < y < WORLD)

    def test_routes_follow_the_streets(self):
        orig = Rects.of(self.layout)
        center = lambda f: ((orig.x0[f] + orig.x1[f]) / 2, (orig.y0[f] + orig.y1[f]) / 2)  # noqa: E731
        a, b = int(self.files[0]), int(self.files[-1])            # different folders
        (ax, ay), (bx, by) = center(a), center(b)
        path = self.city.router.route(ax, ay, a, bx, by, b)
        self.assertEqual(tuple(path[0]), (ax, ay))
        self.assertEqual(tuple(path[-1]), (bx, by))
        steps = np.diff(path, axis=0)
        self.assertTrue(np.all((steps[:, 0] == 0) | (steps[:, 1] == 0)), path)   # only along streets
        self.assertGreaterEqual(len(path), 5)   # out of the house, out of the folder, across, in, in
        # unknown files, folders, the root, unused slots, out of range: a straight line
        root = int(self.layout.root)
        for odd in (None, root, int(self.dirs[0]), int(self.layout.n) - 1, int(self.layout.n) + 5):
            if odd in self.files.tolist():
                continue
            self.assertEqual(len(self.city.router.route(ax, ay, odd, bx, by, b)), 2, odd)
            self.assertEqual(len(self.city.router.route(ax, ay, a, bx, by, odd)), 2, odd)

    def test_a_light_finishes_its_route_before_the_next(self):
        d = Drive(0.0, 0.0)
        d.extend(np.array([(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)]))
        for _ in range(3):
            d.advance(0.05)
        x, y = d.position()
        self.assertTrue(y == 0.0 or x == 10.0)   # on the route
        d.extend(np.array([(10.0, 10.0), (0.0, 10.0)]))   # appended, not a shortcut
        self.assertEqual(tuple(d.path[-1]), (0.0, 10.0))
        self.assertIn((10.0, 10.0), [tuple(p) for p in d.path])
        for _ in range(200):
            d.advance(0.05)
        self.assertAlmostEqual(d.position()[0], 0.0, places=3)

    def test_road_widths_narrow_with_depth(self):
        w = half_width(np.array([1, 2, 3]), 4.0)
        self.assertEqual(w[0], 4.0)
        self.assertTrue(w[0] > w[1] > w[2] > 0)


if __name__ == "__main__":
    unittest.main()
