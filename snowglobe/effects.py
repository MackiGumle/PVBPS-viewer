"""Atmosphere: falling snow whose density follows the run state, and the state banners."""

from __future__ import annotations

import math

import arcade
import numpy as np

from .layers import WORLD, Layer, View
from .source import Run, State, best_file


class SkyLayer(Layer):
    """Night sky with twinkling stars behind the town, and a snow bank around it."""

    def __init__(self, view: View, seed: int = 7, stars: int = 220):
        self.view = view
        rng = np.random.default_rng(seed)
        self.sx = rng.uniform(0, 1, stars)
        self.sy = rng.uniform(0, 1, stars)
        self.phase = rng.uniform(0, 2 * math.pi, stars)
        self.bright = rng.uniform(0.3, 1.0, stars)
        self.has_town = False

    def on_run(self, run: Run) -> None:
        self.has_town = True

    def draw_background(self) -> None:
        w, h, t = self.view.width, self.view.height, self.view.time
        steps = 16  # haze near the horizon, as a soft gradient
        for k in range(steps):
            y0, y1 = h * 0.4 * k / steps, h * 0.4 * (k + 1) / steps
            arcade.draw_lrbt_rectangle_filled(0, w, y0, y1, (30, 40, 80, int(70 * (1 - k / steps))))
        a = (self.bright * (0.6 + 0.4 * np.sin(t * 1.3 + self.phase)) * 255).astype(int)
        for level in (90, 170, 250):
            sel = (a > level - 80) & (a <= level)
            if sel.any():
                pts = np.stack([self.sx[sel] * w, self.sy[sel] * h], axis=1)
                arcade.draw_points(pts.tolist(), (255, 250, 230, level), 2.0)

    def draw_world(self) -> None:
        if not self.has_town:
            return
        bank = 10.0 / max(self.view.zoom, 1e-9)  # ~10 px of snow around the town
        arcade.draw_lrbt_rectangle_filled(-bank, WORLD + bank, -bank, WORLD + bank, (226, 233, 248))

FLAKES = {State.WAITING: 150, State.RUNNING: 400, State.STALLED: 1600, State.FINISHED: 900}
WIND = {State.STALLED: 260.0}


class SnowLayer(Layer):
    MAX = 1600

    def __init__(self, view: View, seed: int = 1):
        self.view = view
        rng = np.random.default_rng(seed)
        self.x = rng.uniform(0, 1, self.MAX)
        self.y = rng.uniform(0, 1, self.MAX)
        self.speed = rng.uniform(25, 70, self.MAX)      # px/s
        self.size = rng.uniform(1.5, 3.5, self.MAX)
        self.phase = rng.uniform(0, 2 * math.pi, self.MAX)
        self.active = 0.0
        self.target = FLAKES[State.WAITING]
        self.wind = 0.0

    def update(self, dt: float, state: State, epochs: list) -> None:
        self.target = FLAKES[state]
        self.active += (self.target - self.active) * min(1.0, dt * 1.5)
        self.wind += (WIND.get(state, 0.0) - self.wind) * min(1.0, dt * 1.0)
        w, h = max(self.view.width, 1), max(self.view.height, 1)
        t = self.view.time
        self.y -= self.speed * dt / h
        self.x += (self.wind + 18.0 * np.sin(t * 0.8 + self.phase)) * dt / w
        wrapped = self.y < 0
        self.y[wrapped] += 1.0
        self.x %= 1.0

    def draw_screen(self) -> None:
        n = int(self.active)
        if n <= 0:
            return
        w, h = self.view.width, self.view.height
        for big in (False, True):  # two sizes so the snow has some depth
            sel = slice(0, n)
            mask = (self.size[sel] > 2.6) == big
            pts = np.stack([self.x[sel][mask] * w, self.y[sel][mask] * h], axis=1)
            if len(pts):
                arcade.draw_points(pts.tolist(), (235, 242, 255, 220 if big else 150), 3.5 if big else 2.0)


def shorten_middle(text: str, limit: int) -> str:
    """`text` cut to `limit` characters by replacing its middle with an ellipsis."""
    if len(text) <= limit:
        return text
    keep = limit - 1
    head = keep // 3
    return text[:head] + "…" + text[len(text) - (keep - head):]


class BannerLayer(Layer):
    """Big centred messages for waiting, stalled and finished runs."""

    TEXT = {
        State.WAITING: ("Waiting for Santa's sleigh…", "start:  mft-tree run <volume> --live <this dir>"),
        State.STALLED: ("Blizzard!", "the run stopped sending news (no heartbeat)"),
        State.FINISHED: ("Merry Christmas!", ""),
    }

    def __init__(self, view: View, source):
        self.view = view
        self.source = source
        self.title = arcade.Text("", 0, 0, (255, 236, 180), 42, anchor_x="center", anchor_y="center", bold=True)
        self.sub = arcade.Text("", 0, 0, (225, 232, 250), 16, anchor_x="center", anchor_y="center")
        self.hint = arcade.Text("", 0, 0, (170, 185, 220), 12, anchor_x="center", anchor_y="center")
        self.state = State.WAITING

    def update(self, dt: float, state: State, epochs: list) -> None:
        self.state = state

    def draw_screen(self) -> None:
        msg = self.TEXT.get(self.state)
        if not msg or self.view.menu_open:
            return
        title, sub = msg
        if self.state == State.WAITING and self.view.notice:
            sub = self.view.notice
        if self.state == State.FINISHED and self.source.run is not None and self.source.last_played is not None:
            best = best_file(self.source.last_played)
            if best is not None:
                # ~9 px per character at 16 pt; keep the file name, shorten the middle
                fit = max(20, int(self.view.width / 9.5) - 20)
                sub = f"the swarm's gift: {shorten_middle(self.source.run.layout.path(best), fit)}"
        cx, cy = self.view.width / 2, self.view.height / 2
        arcade.draw_lrbt_rectangle_filled(0, self.view.width, cy - 60, cy + 60, (5, 8, 22, 170))
        # Changing text or font size re-lays out the text; only do it when it actually changes,
        # and pulse with the colour, which is cheap.
        if self.title.text != title:
            self.title.text = title
        if self.sub.text != sub:
            self.sub.text = sub
        self.title.position = (cx, cy + 14)
        self.sub.position = (cx, cy - 34)
        glow = 0.8 + 0.2 * math.sin(self.view.time * 2.0)
        self.title.color = (255, int(200 + 36 * glow), int(120 + 60 * glow), 255)
        self.title.draw()
        self.sub.draw()
        if self.view.hint:
            if self.hint.text != self.view.hint:
                self.hint.text = self.view.hint
            self.hint.position = (cx, cy - 76)
            arcade.draw_lrbt_rectangle_filled(0, self.view.width, cy - 92, cy - 60, (5, 8, 22, 170))
            self.hint.draw()
