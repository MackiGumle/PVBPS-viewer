"""Window-free tests of the launcher: command lines, when admin is needed, finding the tool,
drives, and a real (non-elevated) launch from a cached tree.

    .venv\\Scripts\\python -m unittest discover -s tests
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from snowglobe import launcher  # noqa: E402
from snowglobe.launcher import Launcher, Paths, RunConfig, build_args, needs_admin  # noqa: E402

EXE = os.environ.get("MFT_TREE_EXE", os.path.join(HERE, "..", "..", "MFT", "target", "release", "mft-tree.exe"))


def flag(args, name):
    return args[args.index(name) + 1] if name in args else None


class CommandLine(unittest.TestCase):
    def setUp(self):
        self.paths = Paths(tool="x.exe", data=r"C:\Users\u\AppData\Local\SnowGlobe", live=r"C:\T\live", parent_pid=4242)

    def test_default_run_reads_only(self):
        args = build_args(RunConfig(), self.paths)
        self.assertEqual(args[:2], ["run", "C:"])
        self.assertEqual(flag(args, "--cache"), r"C:\Users\u\AppData\Local\SnowGlobe\cache\C.cache")
        self.assertEqual(flag(args, "--live"), r"C:\T\live")
        self.assertEqual(flag(args, "--parent-pid"), "4242")
        self.assertEqual(flag(args, "--console-log"), r"C:\Users\u\AppData\Local\SnowGlobe\last-run.log")
        self.assertNotIn("--write", args)
        self.assertNotIn("--rescan", args)

    def test_options_map_to_flags(self):
        cfg = RunConfig(volume="T:", algo="firefly", pop=50, epochs=600, pace_ms=40, rescan=True, footprints=True)
        args = build_args(cfg, self.paths, stamp="20261202-1200")
        self.assertEqual(flag(args, "--algo"), "firefly")
        self.assertEqual(flag(args, "--pop"), "50")
        self.assertEqual(flag(args, "--epochs"), "600")
        self.assertEqual(flag(args, "--pace"), "40")
        self.assertEqual(flag(args, "--cache"), r"C:\Users\u\AppData\Local\SnowGlobe\cache\T.cache")
        self.assertIn("--rescan", args)
        self.assertIn("--write", args)
        self.assertEqual(flag(args, "--log"), r"C:\Users\u\AppData\Local\SnowGlobe\footprints\run-20261202-1200.jsonl")

    def test_admin_only_when_needed(self):
        self.assertFalse(needs_admin(RunConfig(), cache_exists=True))
        self.assertTrue(needs_admin(RunConfig(), cache_exists=False))
        self.assertTrue(needs_admin(RunConfig(rescan=True), cache_exists=True))
        self.assertTrue(needs_admin(RunConfig(footprints=True), cache_exists=True))

    @unittest.skipUnless(os.path.isfile(EXE), "needs a built mft-tree.exe")
    def test_command_line_is_accepted_by_mft_tree(self):
        # `--help` after the arguments makes clap validate the flags without running anything.
        cfg = RunConfig(volume="T:", rescan=True, footprints=True)
        out = subprocess.run([EXE, *build_args(cfg, self.paths), "--help"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)


class StartMenu(unittest.TestCase):
    def test_defaults_are_c_drive_and_read_only(self):
        from snowglobe.start import Menu
        cfg = Menu(["C:", "D:"], ["firefly", "soma"]).config()
        self.assertEqual((cfg.volume, cfg.algo), ("C:", "soma"))
        self.assertFalse(cfg.footprints or cfg.rescan)

    def test_rows_cycle_and_map_to_the_config(self):
        from snowglobe.start import Menu
        m = Menu(["D:", "T:"], ["soma"])
        self.assertEqual(m.config().volume, "D:")      # no C: -> first NTFS drive
        m.rows[0].step(1)
        m.rows[4].step(1)                              # speed: normal -> fast
        m.rows[6].step(-1)                             # footprints wraps to on
        cfg = m.config()
        self.assertEqual((cfg.volume, cfg.pace_ms, cfg.footprints), ("T:", 40, True))


class Discovery(unittest.TestCase):
    def test_explicit_path_wins(self):
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, "mft-tree.exe")
            open(fake, "wb").close()
            self.assertEqual(launcher.find_mft_tree(fake), fake)

    def test_missing_explicit_path_falls_back(self):
        found = launcher.find_mft_tree(r"C:\nope\mft-tree.exe")
        self.assertTrue(found is None or found.endswith("mft-tree.exe"))

    def test_system_drive_is_listed(self):
        self.assertIn("C:", launcher.ntfs_drives())

    @unittest.skipUnless(os.path.isfile(EXE), "needs a built mft-tree.exe")
    def test_algorithms_come_from_the_tool(self):
        self.assertIn("soma", launcher.algorithms(EXE))
        self.assertIn("firefly", launcher.algorithms(EXE))

    def test_algorithms_fallback_without_tool(self):
        self.assertEqual(launcher.algorithms(None), launcher.DEFAULT_ALGORITHMS)


@unittest.skipUnless(os.path.isfile(EXE), "needs a built mft-tree.exe")
class RealLaunch(unittest.TestCase):
    """A launch that needs no admin: an image file as the volume and a prepared cache."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sg-launch-")
        self.data = os.path.join(self.tmp, "data")
        self.lnch = Launcher(EXE, data_dir=self.data, live_root=os.path.join(self.tmp, "live"))

    def tearDown(self):
        self.lnch.cleanup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_missing_tool_is_reported(self):
        with self.assertRaises(launcher.LaunchError):
            Launcher(None, data_dir=self.data, live_root=self.tmp).launch(RunConfig())

    def test_failed_run_reports_exit_code_and_log(self):
        # A volume that doesn't exist, with a "cache" present so no elevation is attempted:
        # the cache is unreadable, the scan fails, and the error lands in the console log.
        cfg = RunConfig(volume="Q:", epochs=5, pace_ms=0)
        os.makedirs(os.path.dirname(self.lnch.paths().cache("Q:")), exist_ok=True)
        with open(self.lnch.paths().cache("Q:"), "wb") as f:
            f.write(b"not a cache")
        self.assertFalse(self.lnch.needs_admin(cfg))
        self.lnch.launch(cfg)
        deadline = time.time() + 20
        while self.lnch.status() is None and time.time() < deadline:
            time.sleep(0.05)
        self.assertNotEqual(self.lnch.status(), 0)
        self.assertTrue(any("rror" in ln for ln in self.lnch.log_tail()), self.lnch.log_tail())

    def test_stale_session_dirs_are_swept(self):
        root = os.path.join(self.tmp, "live2")
        os.makedirs(os.path.join(root, "live-999999", "1"))
        os.makedirs(os.path.join(root, f"live-{os.getpid()}"))
        Launcher(EXE, data_dir=self.data, live_root=root)
        self.assertFalse(os.path.exists(os.path.join(root, "live-999999")))
        self.assertTrue(os.path.exists(os.path.join(root, f"live-{os.getpid()}")))


if __name__ == "__main__":
    unittest.main()
