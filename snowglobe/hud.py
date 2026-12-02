"""Run information panel and the hover tooltip."""

from __future__ import annotations

import arcade
import numpy as np

import mftview

from .layers import Layer, View
from .source import Run, State, best_file


def human(b: int) -> str:
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    v, u = float(b), 0
    while v >= 1024 and u < len(units) - 1:
        v, u = v / 1024, u + 1
    return f"{int(v)} B" if u == 0 else f"{v:.2f} {units[u]}"


class HudLayer(Layer):
    def __init__(self, view: View, source):
        self.view = view
        self.source = source
        self.run: Run | None = None
        self.lines = arcade.Text("", 16, 0, (235, 240, 255), 12, multiline=True, width=900,
                                 anchor_y="top", font_name=("Consolas", "Courier New"))
        self.tip = arcade.Text("", 0, 0, (20, 20, 30), 11, multiline=True, width=520,
                               anchor_y="top", font_name=("Consolas", "Courier New"))
        self._text = ""
        self._tip_for = None

    def on_run(self, run: Run) -> None:
        self.run = run
        self._tip_for = None

    def update(self, dt: float, state: State, epochs: list) -> None:
        run, e = self.run, self.source.last_played
        if run is None:
            text = "mft-tree snow globe\nwaiting for a run…"
        else:
            m = run.live.meta
            lines = [
                f"{m.get('algo', '?')}  {m.get('params', '')}".rstrip(),
                f"{m.get('root', run.layout.prefix)}   fitness {m.get('fitness', '?')}, area {m.get('weight', '?')}",
            ]
            if e is not None:
                best = best_file(e)
                lines += [
                    f"epoch {e.epoch + 1}/{run.live.epochs_total}   best {e.best:.3f}   mean {e.mean:.3f}",
                    f"evaluations {e.evaluations:,}   queued {self.source.backlog}   {state.value}",
                ]
                if best is not None:
                    lines.append(f"★ {run.layout.path(best)}  ({human(int(run.layout.size[best]))})")
            text = "\n".join(lines)
        if text != self._text:  # re-layout only when something changed
            self._text = text
            self.lines.text = text

    def draw_screen(self) -> None:
        if not self.view.show_hud or self.view.menu_open:
            return
        self.lines.y = self.view.height - 14
        arcade.draw_lrbt_rectangle_filled(8, min(self.view.width - 8, 16 + self.lines.content_width + 12),
                                          self.lines.y - self.lines.content_height - 10, self.view.height - 6,
                                          (5, 8, 22, 175))
        self.lines.draw()
        self._draw_tip()

    def _draw_tip(self) -> None:
        r = self.view.hover
        if r is None or self.run is None:
            return
        lay = self.run.layout
        if r != self._tip_for:
            self._tip_for = r
            kind = "district" if lay.flags[r] & mftview.FLAG_DIR else "house"
            self.tip.text = f"{lay.name(r)}  ({kind})\n{human(int(lay.size[r]))}\n{lay.path(r)}"
        mx, my = self.view.mouse
        x = min(mx + 16, self.view.width - self.tip.content_width - 16)
        y = max(my - 12, self.tip.content_height + 12)
        self.tip.x, self.tip.y = x, y
        arcade.draw_lrbt_rectangle_filled(x - 6, x + self.tip.content_width + 6,
                                          y - self.tip.content_height - 6, y + 6, (250, 246, 235, 235))
        self.tip.draw()
