"""The window: cameras, input, the run source and the ordered layer list."""

from __future__ import annotations

import os
import time

import arcade
import pyglet
from PIL import Image

from .city import LampsLayer, MarkingsLayer, SignsLayer, SmokeLayer, TracksLayer, TrafficLayer, TreeLayer
from .effects import BannerLayer, SkyLayer, SnowLayer
from .hud import HudLayer
from .launcher import Launcher
from .layers import WORLD, Layer, View
from .palette import SKY
from .picking import Picker
from .session import LaunchSession
from .source import RunSource
from .swarm import SwarmLayer
from .town import CityLayer, TownLayer
from .visits import VisitsLayer

ZOOM_STEP = 1.15
FOLLOW_EASE = 4.0


class SnowGlobeWindow(arcade.Window):
    def __init__(self, live_dir: str | None, speed: float = 20.0, size=(1280, 800), fullscreen=False,
                 visible=True, launcher: Launcher | None = None):
        """Watch mode: follow `live_dir`. Launch mode (`launcher` given): start screen first,
        runs are started by the game itself."""
        super().__init__(size[0], size[1], "Snow Globe · mft-tree", fullscreen=fullscreen,
                         resizable=True, visible=visible, vsync=True)
        self._set_icon()
        self.scene = View(width=self.width, height=self.height)
        self.source = RunSource(live_dir or (launcher.session if launcher else "."), speed=speed)
        self.world_cam = arcade.Camera2D()
        self.ui_cam = arcade.Camera2D()
        self.picker: Picker | None = None

        city = CityLayer()        # the street map; must come before every layer that reads it
        self.town = TownLayer(self.ctx, self.scene, city)
        self.swarm = SwarmLayer(self.ctx, self.scene, city)
        # Drawing order; every phase walks the same list.
        self.layers: list[Layer] = [
            SkyLayer(self.scene),
            city,
            self.town,
            MarkingsLayer(self.ctx, self.scene, city),
            TracksLayer(self.ctx, self.scene, city, self.swarm),
            VisitsLayer(self.town),
            LampsLayer(self.ctx, self.scene, city),
            TrafficLayer(self.ctx, self.scene, city, self.swarm),
            SmokeLayer(self.ctx, self.scene, city),
            TreeLayer(self.scene, city),
            self.swarm,
            SnowLayer(self.scene),
            SignsLayer(self.scene, city),
            HudLayer(self.scene, self.source),
            BannerLayer(self.scene, self.source),
        ]
        self.session: LaunchSession | None = None
        if launcher is not None:
            self.session = LaunchSession(self.scene, self.source, launcher)
            self.layers += [self.session, self.session.start]   # the start screen draws on top
        self.background_color = SKY
        self._start: tuple[float, int | None] = (1.0, None)
        self.reset_view()

    def _set_icon(self) -> None:
        """Title bar / taskbar icon; `assets/` sits next to the package (also when frozen)."""
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "snowglobe.ico")
        try:
            ico = Image.open(path).ico
            images = []
            for s in (16, 32, 48, 256):
                img = ico.getimage((s, s)).convert("RGBA").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                images.append(pyglet.image.ImageData(s, s, "RGBA", img.tobytes()))
            self.set_icon(*images)
        except (OSError, KeyError, AttributeError):
            pass  # cosmetic only

    # ---- coordinates -------------------------------------------------------------------
    def screen_to_world(self, sx: float, sy: float) -> tuple[float, float]:
        cx, cy = self.world_cam.position
        z = self.world_cam.zoom
        return cx + (sx - self.width / 2) / z, cy + (sy - self.height / 2) / z

    def _fit_zoom(self) -> float:
        return min(self.width, self.height) * 0.92 / WORLD

    def reset_view(self) -> None:
        self.world_cam.position = (WORLD / 2, WORLD / 2)
        self.world_cam.zoom = self._fit_zoom()
        self.scene.zoom = self.world_cam.zoom
        self.scene.follow = None
        self._fitted = True    # the whole town fits the window; kept that way on resize

    def start_view(self, zoom: float = 1.0, follow: int | None = None) -> None:
        """Initial zoom (relative to the whole town) and individual to follow."""
        self.reset_view()
        self.world_cam.zoom *= zoom
        self.scene.zoom = self.world_cam.zoom
        self.scene.follow = follow
        self._start = (zoom, follow)
        self._fitted = zoom == 1.0

    # ---- frame -------------------------------------------------------------------------
    def on_update(self, dt: float) -> None:
        self.scene.time += dt
        self.scene.zoom = self.world_cam.zoom
        self.scene.center = tuple(self.world_cam.position)
        new_run, epochs = self.source.poll(dt)
        if new_run:
            run = self.source.run
            self.picker = Picker(run.layout)
            for layer in self.layers:
                layer.on_run(run)
            self.start_view(*self._start)
        for layer in self.layers:
            layer.update(dt, self.source.state, epochs)
        if self.scene.follow is not None and self.scene.follow < len(self.swarm.pos):
            tx, ty = self.swarm.pos[self.scene.follow]
            cx, cy = self.world_cam.position
            k = 1.0 - pow(2.718281828, -FOLLOW_EASE * dt)
            self.world_cam.position = (cx + (tx - cx) * k, cy + (ty - cy) * k)

    def on_draw(self) -> None:
        self.clear()
        self.scene.zoom = self.world_cam.zoom
        self.scene.center = tuple(self.world_cam.position)
        self.ui_cam.use()
        for layer in self.layers:
            layer.draw_background()
        self.world_cam.use()
        for layer in self.layers:
            layer.draw_world()
        self.ui_cam.use()
        for layer in self.layers:
            layer.draw_screen()

    # ---- input -------------------------------------------------------------------------
    def on_resize(self, width: int, height: int) -> None:
        super().on_resize(width, height)
        self.scene.width, self.scene.height = width, height
        self.ui_cam.match_window(position=True)  # screen layers: (0, 0) = bottom-left again
        self.world_cam.match_window()            # keeps looking at the same spot of the town
        if self._fitted:                         # an untouched view keeps fitting the window
            follow = self.scene.follow
            self.reset_view()
            self.scene.follow = follow
        self.scene.zoom = self.world_cam.zoom

    @property
    def menu(self):
        """The start screen, while it is open."""
        return self.session.start if self.session and self.scene.menu_open else None

    def on_mouse_motion(self, x: float, y: float, dx: float, dy: float) -> None:
        self.scene.mouse = (x, y)
        if self.menu:
            self.menu.motion(x, y)
            return
        if self.picker is None:
            return
        wx, wy = self.screen_to_world(x, y)
        inside = 0 <= wx <= WORLD and 0 <= wy <= WORLD
        self.scene.hover = self.picker.locate(wx / WORLD, wy / WORLD) if inside else None

    def on_mouse_scroll(self, x: int, y: int, scroll_x: float, scroll_y: float) -> None:
        if self.menu:
            return
        before = self.screen_to_world(x, y)
        self.world_cam.zoom = min(max(self.world_cam.zoom * ZOOM_STEP ** scroll_y, 0.05), 5000.0)
        after = self.screen_to_world(x, y)
        cx, cy = self.world_cam.position
        self.world_cam.position = (cx + before[0] - after[0], cy + before[1] - after[1])
        self.scene.zoom = self.world_cam.zoom
        self._fitted = False

    def on_mouse_drag(self, x, y, dx, dy, buttons, modifiers) -> None:
        if self.menu:
            return
        cx, cy = self.world_cam.position
        z = self.world_cam.zoom
        self.world_cam.position = (cx - dx / z, cy - dy / z)
        self.scene.follow = None
        self._fitted = False
        self.on_mouse_motion(x, y, dx, dy)

    def on_mouse_press(self, x, y, button, modifiers) -> None:
        if self.menu:
            self.menu.click(x, y, button)
            return
        if button == arcade.MOUSE_BUTTON_LEFT:
            self.scene.follow = self.swarm.nearest(*self.screen_to_world(x, y))

    def on_key_press(self, key, modifiers) -> None:
        if self.menu and self.menu.key(key):
            return
        if key == arcade.key.F:
            self.set_fullscreen(not self.fullscreen)
        elif key == arcade.key.ESCAPE and self.menu:
            self.close()
        elif self.menu:
            return
        elif key == arcade.key.N and self.session:
            self.session.new_run()
        elif key == arcade.key.T:
            self.scene.show_trails = not self.scene.show_trails
        elif key == arcade.key.H:
            self.scene.show_hud = not self.scene.show_hud
        elif key == arcade.key.R:
            self.reset_view()
        elif key == arcade.key.ESCAPE:
            if self.scene.follow is not None:
                self.scene.follow = None
            else:
                self.close()

    def close(self) -> None:
        if self.session:
            self.session.cleanup()   # the run sees the game is gone and stops by itself
        super().close()

    # ---- offscreen rendering (tests, screenshots) --------------------------------------
    def render_frames(self, frames: int, dt: float = 1 / 60) -> float:
        """Runs `frames` update+draw steps without the event loop; returns the mean FPS."""
        start = time.perf_counter()
        for _ in range(frames):
            self.on_update(dt)
            self.on_draw()
        self.ctx.finish()
        return frames / max(time.perf_counter() - start, 1e-9)
