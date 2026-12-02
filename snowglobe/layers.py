"""The layer protocol. The window owns an ordered list of layers and calls each phase on all of
them; adding an effect means adding a layer, nothing else changes."""

from __future__ import annotations

from dataclasses import dataclass, field

from .source import Run, State

WORLD = 1000.0  # the treemap's unit square is drawn as WORLD x WORLD world units


@dataclass
class View:
    """Shared, read-only-ish view state the window updates and layers read."""

    zoom: float = 1.0               # screen pixels per world unit
    center: tuple[float, float] = (WORLD / 2, WORLD / 2)  # world point at the window centre
    width: int = 1280               # window size in pixels
    height: int = 800
    mouse: tuple[float, float] = (0.0, 0.0)  # screen coordinates
    time: float = 0.0               # seconds since start
    show_trails: bool = True
    show_hud: bool = True
    follow: int | None = None       # individual the camera follows
    hover: int | None = None        # record under the mouse
    menu_open: bool = False         # the start screen covers everything (HUD and banners hide)
    notice: str = ""                # subtitle while waiting for a run (e.g. "scanning C:")
    hint: str = ""                  # small line under a finished run's banner
    toggles: dict = field(default_factory=dict)


class Layer:
    """Every phase is optional; the defaults do nothing."""

    def on_run(self, run: Run) -> None:
        """A new run was opened (layout and live files are ready)."""

    def update(self, dt: float, state: State, epochs: list) -> None:
        """`epochs`: the epochs released by the playback queue this frame (oldest first)."""

    def draw_background(self) -> None:
        """Draw in screen pixels, before the world (the UI camera is active)."""

    def draw_world(self) -> None:
        """Draw in world coordinates (the world camera is active)."""

    def draw_screen(self) -> None:
        """Draw in screen pixels (the UI camera is active)."""
