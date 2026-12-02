"""Snow Globe.

    SnowGlobe.exe  /  python -m snowglobe       start screen; the game runs mft-tree itself
    python -m snowglobe LIVE_DIR                watch runs started elsewhere (mft-tree run --live LIVE_DIR)
    python -m snowglobe --no-launch             the same, for %TEMP%\\mftlive
    ... --screenshot PNG --frames N             render offscreen, save a screenshot, exit
"""

from __future__ import annotations

import argparse
import os
import tempfile

import arcade

from .app import SnowGlobeWindow
from .launcher import Launcher, find_mft_tree


def main() -> None:
    ap = argparse.ArgumentParser(prog="snowglobe", description="Christmas viewer for mft-tree runs")
    ap.add_argument("live_dir", nargs="?",
                    help="watch this directory (given to `mft-tree run --live`) instead of starting runs")
    ap.add_argument("--no-launch", action="store_true", help="watch %%TEMP%%\\mftlive instead of starting runs")
    ap.add_argument("--mft", metavar="EXE", help="mft-tree.exe to start (default: next to this program)")
    ap.add_argument("--speed", type=float, default=20.0, help="epochs shown per second when watching (default 20)")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--size", default="1280x800", help="window size WxH")
    ap.add_argument("--screenshot", metavar="PNG", help="render offscreen, save a screenshot and exit")
    ap.add_argument("--frames", type=int, default=120, help="frames to render before the screenshot")
    ap.add_argument("--zoom", type=float, default=1.0, help="zoom factor relative to the whole town")
    ap.add_argument("--follow", type=int, help="follow this individual from the start")
    a = ap.parse_args()

    launcher = None
    if a.live_dir is None and a.no_launch:
        a.live_dir = os.path.join(tempfile.gettempdir(), "mftlive")
    elif a.live_dir is None:
        launcher = Launcher(find_mft_tree(a.mft))

    w, h = (int(v) for v in a.size.lower().split("x"))
    if a.screenshot:
        win = SnowGlobeWindow(a.live_dir, a.speed, (w, h), visible=False, launcher=launcher)
        win.start_view(a.zoom, a.follow)
        fps = win.render_frames(a.frames)
        arcade.get_image(0, 0, w, h).save(a.screenshot)
        print(f"saved {a.screenshot} after {a.frames} frames ({fps:.0f} FPS, state {win.source.state.value})")
        win.close()
        return
    win = SnowGlobeWindow(a.live_dir, a.speed, (w, h), fullscreen=a.fullscreen, launcher=launcher)
    win.start_view(a.zoom, a.follow)
    arcade.run()


if __name__ == "__main__":
    main()
