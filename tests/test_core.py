"""Window-free tests: run source, picking, palette, visits. Uses `mft-tree ipc-selftest`.

    .venv\\Scripts\\python -m unittest discover -s tests
"""

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import mftview  # noqa: E402  (linked from the MFT repo by setup.ps1)
from snowglobe.palette import colors, districts  # noqa: E402
from snowglobe.picking import Picker  # noqa: E402
from snowglobe.source import RunSource, State, best_file  # noqa: E402
from snowglobe.visits import Visits  # noqa: E402

EXE = os.environ.get("MFT_TREE_EXE", os.path.join(HERE, "..", "..", "MFT", "target", "release", "mft-tree.exe"))


def selftest(live_dir, epochs, pop=4, k=256):
    out = subprocess.run([EXE, "ipc-selftest", live_dir, "--epochs", str(epochs), "--pop", str(pop), "--k", str(k)],
                         check=True, capture_output=True, text=True)
    return out.stdout.strip()


def patch_live(live_dir, run_id, state, heartbeat_ms):
    """Rewrites state and heartbeat of a finished selftest run (simulates a live/stalled run)."""
    with open(os.path.join(live_dir, f"live-{run_id}.bin"), "r+b") as f:
        f.seek(72)
        f.write(struct.pack("<I", state))
        f.seek(80)
        f.write(struct.pack("<Q", heartbeat_ms))


@unittest.skipUnless(os.path.exists(EXE), f"build mft-tree first ({EXE})")
class CoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="snowglobe-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_waiting_then_playback_then_finished(self):
        src = RunSource(self.dir, speed=10.0)
        new, released = src.poll(0.1)
        self.assertEqual((new, released, src.state), (False, [], State.WAITING))

        selftest(self.dir, epochs=50)
        new, released = src.poll(0.0)
        self.assertTrue(new)
        self.assertEqual(released, [])
        self.assertEqual(src.state, State.RUNNING, "finished run but epochs still queued")
        _, released = src.poll(1.0)
        self.assertEqual([e.epoch for e in released], list(range(10)))
        _, released = src.poll(0.55)
        self.assertEqual([e.epoch for e in released], list(range(10, 15)))
        for _ in range(10):
            src.poll(1.0)
        self.assertEqual(src.state, State.FINISHED)
        self.assertEqual(src.last_played.epoch, 49)
        src.run.layout.close(), src.run.live.close()

    def test_unknown_records_from_the_run_become_none(self):
        # The selftest reports file = epoch + individual, far beyond its 21 records: the viewer
        # must not trust such indices (a crash of the frozen game, found by the smoke test).
        selftest(self.dir, epochs=300, pop=12)
        src = RunSource(self.dir, speed=1000.0)
        src.poll(0.0)
        n = src.run.layout.n
        played = []
        for _ in range(5):
            played += src.poll(1.0)[1]
        self.assertTrue(played)
        for e in played:
            ok = e.file != mftview.NONE
            self.assertTrue((e.file[ok] < n).all())
            best = best_file(e)
            if best is not None:
                src.run.layout.path(best)  # resolvable
        self.assertIsNone(best_file(played[-1]))  # epoch 299: every index is out of range
        src.run.layout.close(), src.run.live.close()

    def test_light_sizes_follow_the_disk_within_limits(self):
        from snowglobe.swarm import on_screen, typical_house
        selftest(self.dir, epochs=5)
        layout, live = mftview.open_current(self.dir)
        files = int(((layout.flags & mftview.FLAG_IN_LAYOUT) != 0).sum()
                    - ((layout.flags & mftview.FLAG_IN_LAYOUT & mftview.FLAG_DIR) != 0).sum())
        self.assertAlmostEqual(typical_house(layout), 1000.0 / files ** 0.5)
        self.assertEqual(on_screen(2.0, 10.0, 1.0, (18.0, 90.0)), 20.0)   # in range: proportional
        self.assertEqual(on_screen(2.0, 0.5, 1.0, (18.0, 90.0)), 18.0)    # huge disk: minimum
        self.assertEqual(on_screen(2.0, 50.0, 4.0, (18.0, 90.0)), 90.0)   # zoomed in: maximum
        layout.close(), live.close()

    def test_switches_to_a_new_run(self):
        src = RunSource(self.dir, poll_every=0.5)
        first = selftest(self.dir, epochs=5)
        src.poll(0.0)
        self.assertEqual(src.run.run_id, first)
        second = selftest(self.dir, epochs=5)
        new, _ = src.poll(0.1)
        self.assertFalse(new, "current is only re-read every poll_every seconds")
        new, _ = src.poll(0.5)
        self.assertTrue(new)
        self.assertEqual(src.run.run_id, second)
        src.run.layout.close(), src.run.live.close()

    def test_running_and_stalled_states(self):
        run_id = selftest(self.dir, epochs=5)
        patch_live(self.dir, run_id, state=0, heartbeat_ms=int(time.time() * 1000))
        src = RunSource(self.dir, speed=1000.0)
        src.poll(0.0)
        src.poll(1.0)
        self.assertEqual(src.state, State.RUNNING)
        src.run.layout.close(), src.run.live.close()

        patch_live(self.dir, run_id, state=0, heartbeat_ms=int(time.time() * 1000) - 10_000)
        src = RunSource(self.dir, speed=1000.0)
        src.poll(0.0)
        src.poll(1.0)
        self.assertEqual(src.state, State.STALLED)
        src.run.layout.close(), src.run.live.close()

    def test_backlog_is_capped(self):
        selftest(self.dir, epochs=200)
        src = RunSource(self.dir, speed=10.0, max_lag=5.0, keep_ring=False)
        src.poll(0.0)
        self.assertEqual(src.backlog, 50)  # only the newest 5 s of playback is kept
        _, released = src.poll(0.1)
        self.assertEqual(released[0].epoch, 150)
        src.run.layout.close(), src.run.live.close()

    def test_freshly_opened_run_plays_the_whole_ring(self):
        selftest(self.dir, epochs=400, k=256)
        src = RunSource(self.dir, speed=10.0, max_lag=5.0)
        src.poll(0.0)
        self.assertEqual(src.backlog, 256)
        _, released = src.poll(0.1)
        self.assertEqual(released[0].epoch, 144)  # oldest epoch still in the ring
        src.run.layout.close(), src.run.live.close()

    def test_picking_round_trips_file_centres(self):
        selftest(self.dir, epochs=1)
        layout, live = mftview.open_current(self.dir)
        picker = Picker(layout)
        files = [i for i in range(layout.n) if layout.flags[i] & mftview.FLAG_IN_LAYOUT and not layout.flags[i] & mftview.FLAG_DIR]
        self.assertEqual(len(files), 12)
        for i in files:
            cx, cy = float(layout.x[i] + layout.w[i] / 2), float(layout.y[i] + layout.h[i] / 2)
            self.assertEqual(picker.locate(cx, cy), i)
        for p in [(0.0, 0.0), (1.0, 1.0), (0.5, 0.0), (1.0, 0.3)]:
            self.assertIn(picker.locate(*p), files)
        layout.close(), live.close()

    def test_palette_and_visits(self):
        selftest(self.dir, epochs=10, pop=4)
        layout, live = mftview.open_current(self.dir)
        anc = districts(layout)
        self.assertEqual(list(anc[[6, 7, 8]]), [6, 7, 8], "top-level dirs are their own district")
        self.assertEqual(list(anc[[9, 13, 17]]), [6, 7, 8])
        self.assertEqual(anc[5], -1)
        rgb = colors(layout)
        self.assertEqual((rgb.shape, rgb.dtype), ((layout.n, 3), np.float32))
        self.assertTrue(np.all((rgb >= 0) & (rgb <= 1)))

        epochs, _ = live.read(0)
        visits = Visits(int(layout.n))
        changed = visits.add(epochs)
        # selftest files are (n + i) wrapping; only records < n count
        expected = [f for e in epochs for f in e.file.tolist() if f < layout.n]
        self.assertEqual(int(visits.counts.sum()), len(expected))
        self.assertEqual(sorted(changed.tolist()), sorted(set(expected)))
        layout.close(), live.close()


if __name__ == "__main__":
    unittest.main()
