"""The start screen: pick a disk and a few options, then Start. Shown over the (dimmed) town
while no run is being started or watched. It only builds a `RunConfig`; launching is the
window's job (through `launcher`)."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Callable

import arcade

from .launcher import Launcher, RunConfig, algorithms, ntfs_drives
from .layers import Layer, View

GOLD = (255, 214, 120)
ICE = (225, 232, 250)
DIM = (150, 165, 200)
RED = (255, 130, 120)
PANEL_W = 660
ROW_H = 34


@dataclass
class Choice:
    """One menu row: a label and a list of values to cycle through."""

    label: str
    values: list
    index: int = 0
    show: Callable[[object], str] = str

    @property
    def value(self):
        return self.values[self.index]

    def step(self, d: int) -> None:
        self.index = (self.index + d) % len(self.values)


def _yes_no(on: str, off: str = "off") -> Callable[[bool], str]:
    return lambda v: on if v else off


SPEEDS = [("slow", 200), ("normal", 100), ("fast", 40)]


@dataclass
class Menu:
    """The rows and the `RunConfig` they make. Window-free, so it can be tested."""

    drives: list[str]
    algos: list[str]
    rows: list[Choice] = field(default_factory=list)

    def __post_init__(self):
        drives = self.drives or ["C:"]
        algos = self.algos or ["soma"]
        self.rows = [
            Choice("Disk", drives, drives.index("C:") if "C:" in drives else 0),
            Choice("Algorithm", algos, algos.index("soma") if "soma" in algos else 0),
            Choice("Swarm size", [10, 20, 30, 50, 100], 2, lambda v: f"{v} lights"),
            Choice("Epochs", [100, 300, 600, 1000], 1),
            Choice("Speed", SPEEDS, 1, lambda v: v[0]),
            Choice("Rescan the disk", [False, True], 0, _yes_no("yes", "no")),
            Choice("Footprints", [False, True], 0, _yes_no("on: write into visited files", "off")),
        ]

    def config(self) -> RunConfig:
        vol, algo, pop, epochs, speed, rescan, footprints = (r.value for r in self.rows)
        return RunConfig(volume=vol, algo=algo, pop=pop, epochs=epochs, pace_ms=speed[1],
                         rescan=rescan, footprints=footprints)


def admin_note(launcher: Launcher, cfg: RunConfig) -> tuple[str, bool]:
    """The line under the options explaining whether Windows will ask for admin rights."""
    if not launcher.needs_admin(cfg):
        t = os.path.getmtime(launcher.paths().cache(cfg.volume))
        return f"No administrator rights needed: reusing the scan of {cfg.volume} from {time.strftime('%d %b %H:%M', time.localtime(t))}.", False
    why = ("footprints write into your files" if cfg.footprints
           else "a fresh scan reads the disk directly" if cfg.rescan
           else f"the first scan of {cfg.volume} reads the disk directly")
    return f"Windows will ask for administrator rights: {why}.", True


class StartLayer(Layer):
    def __init__(self, view: View, launcher: Launcher, on_start: Callable[[RunConfig], None]):
        self.view = view
        self.launcher = launcher
        self.on_start = on_start
        self.menu = Menu(ntfs_drives(), algorithms(launcher.tool))
        self.selected = 0
        self.errors: list[str] = []
        self.title = arcade.Text("Snow Globe", 0, 0, GOLD, 34, anchor_x="center", bold=True)
        self.subtitle = arcade.Text("Christmas lights search your disk for its biggest files", 0, 0, ICE, 13,
                                    anchor_x="center")
        self.labels = [arcade.Text(r.label, 0, 0, ICE, 14, anchor_y="center") for r in self.menu.rows]
        self.values = [arcade.Text("", 0, 0, ICE, 14, anchor_y="center") for _ in self.menu.rows]
        self.info = arcade.Text("", 0, 0, ICE, 11, multiline=True, width=PANEL_W - 60, anchor_y="top")
        self.start_text = arcade.Text("Start", 0, 0, (40, 20, 10), 18, anchor_x="center", anchor_y="center", bold=True)
        self.help = arcade.Text("↑↓ choose   ←→ change   Enter start   Esc quit", 0, 0, DIM, 11, anchor_x="center")
        self._rects: list[tuple[float, float, float, float]] = []   # row hit boxes (l, r, b, t)
        self._button = (0.0, 0.0, 0.0, 0.0)
        if launcher.tool is None:
            self.errors = ["mft-tree.exe was not found. Keep it in the same folder as SnowGlobe.exe."]

    # ---- control ----------------------------------------------------------------------------
    def open(self, errors: list[str] | None = None) -> None:
        self.errors = errors or ([] if self.launcher.tool else self.errors)
        self.view.menu_open = True

    def start(self) -> None:
        if self.launcher.tool is None:
            return
        self.view.menu_open = False
        self.errors = []
        self.on_start(self.menu.config())

    def key(self, key: int) -> bool:
        """Handles a key while the menu is open; returns whether it was used."""
        rows = self.menu.rows
        if key == arcade.key.UP:
            self.selected = (self.selected - 1) % len(rows)
        elif key == arcade.key.DOWN:
            self.selected = (self.selected + 1) % len(rows)
        elif key in (arcade.key.LEFT, arcade.key.RIGHT):
            rows[self.selected].step(-1 if key == arcade.key.LEFT else 1)
        elif key in (arcade.key.ENTER, arcade.key.NUM_ENTER):
            self.start()
        else:
            return False
        return True

    def _hit(self, x: float, y: float) -> int | None:
        for i, (l, r, b, t) in enumerate(self._rects):
            if l <= x <= r and b <= y <= t:
                return i
        return None

    def motion(self, x: float, y: float) -> None:
        i = self._hit(x, y)
        if i is not None:
            self.selected = i

    def click(self, x: float, y: float, button: int) -> None:
        l, r, b, t = self._button
        if l <= x <= r and b <= y <= t:
            self.start()
            return
        i = self._hit(x, y)
        if i is not None:
            self.selected = i
            self.menu.rows[i].step(-1 if button == arcade.MOUSE_BUTTON_RIGHT else 1)

    # ---- drawing ----------------------------------------------------------------------------
    @staticmethod
    def _set(text: arcade.Text, value: str, color=None) -> None:
        if text.text != value:   # re-layout only on change
            text.text = value
        if color is not None and tuple(text.color[:3]) != tuple(color[:3]):
            text.color = color

    def draw_screen(self) -> None:
        if not self.view.menu_open:
            return
        w, h = self.view.width, self.view.height
        rows = self.menu.rows
        cfg = self.menu.config()
        note, admin = admin_note(self.launcher, cfg) if self.launcher.tool else ("", False)
        info = [note]
        if cfg.footprints:
            info.append("Footprints add a small hidden stream (:swarm) to every visited file. "
                        "Your files' contents and dates stay the same; see the README to remove them.")
        info += self.errors
        self._set(self.info, "\n".join(info), RED if self.errors else (GOLD if admin else ICE))

        panel_h = 150 + len(rows) * ROW_H + 20 + self.info.content_height + 100
        cx, top = w / 2, h / 2 + panel_h / 2
        arcade.draw_lrbt_rectangle_filled(0, w, 0, h, (4, 8, 24, 150))
        arcade.draw_lrbt_rectangle_filled(cx - PANEL_W / 2, cx + PANEL_W / 2, top - panel_h, top, (12, 20, 48, 235))
        arcade.draw_lrbt_rectangle_outline(cx - PANEL_W / 2, cx + PANEL_W / 2, top - panel_h, top, (200, 215, 245), 2)

        self.title.position = (cx, top - 56)
        self.subtitle.position = (cx, top - 84)
        self.title.draw()
        self.subtitle.draw()

        y = top - 130
        left, right = cx - PANEL_W / 2 + 34, cx + PANEL_W / 2 - 34
        self._rects = []
        for i, (row, label, value) in enumerate(zip(rows, self.labels, self.values)):
            sel = i == self.selected
            if sel:
                arcade.draw_lrbt_rectangle_filled(left - 12, right + 12, y - ROW_H / 2, y + ROW_H / 2, (40, 58, 110, 255))
            warn = row.label == "Footprints" and row.value
            self._set(label, row.label, GOLD if sel else ICE)
            self._set(value, f"‹  {row.show(row.value)}  ›", RED if warn else (GOLD if sel else ICE))
            label.position = (left, y)
            value.position = (cx - 60, y)
            label.draw()
            value.draw()
            self._rects.append((left - 12, right + 12, y - ROW_H / 2, y + ROW_H / 2))
            y -= ROW_H

        y -= 6
        self.info.position = (left, y)
        self.info.draw()

        by = top - panel_h + 64
        bw, bh = 180, 44
        self._button = (cx - bw / 2, cx + bw / 2, by - bh / 2, by + bh / 2)
        ok = self.launcher.tool is not None
        arcade.draw_lrbt_rectangle_filled(*self._button, GOLD if ok else (90, 90, 100))
        self.start_text.position = (cx, by)
        self.start_text.draw()
        self.help.position = (cx, top - panel_h + 18)
        self.help.draw()
