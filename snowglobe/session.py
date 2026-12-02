"""Launch mode: the start screen starts mft-tree, the run source follows the new run, and a
failed run sends the player back to the start screen with the reason. A `Layer`, so the window
only adds it to its list."""

from __future__ import annotations

from .launcher import LaunchError, Launcher, RunConfig
from .layers import Layer, View
from .source import RunSource, State
from .start import StartLayer

NO_RUN_GRACE = 1.5  # seconds a cleanly exited run gets to show up before it counts as failed


class LaunchSession(Layer):
    def __init__(self, view: View, source: RunSource, launcher: Launcher):
        self.view = view
        self.source = source
        self.launcher = launcher
        self.start = StartLayer(view, launcher, self.request)
        self._pending: RunConfig | None = None
        self._pending_frames = 0
        self._exited_for = 0.0
        self._reported = True
        view.menu_open = True

    # ---- called by the start screen and the window ----------------------------------------
    def request(self, cfg: RunConfig) -> None:
        """Start a run, after two frames, so the "asking for rights" notice is on screen
        before the UAC prompt takes over the desktop."""
        self._pending, self._pending_frames = cfg, 2
        self.view.notice = ("Asking Windows for administrator rights…" if self.launcher.needs_admin(cfg)
                            else "Starting…")
        self.view.hint = ""
        self.source.reset(self.launcher.session)

    def new_run(self) -> None:
        """Back to the start screen (N), once the current run is over."""
        if self._pending is None and (self.launcher.status() is not None or self.source.state == State.FINISHED):
            self.view.hint = ""
            self.start.open()

    def cleanup(self) -> None:
        self.launcher.cleanup()

    # ---- frame --------------------------------------------------------------------------------
    def _launch(self, cfg: RunConfig) -> None:
        scanning = cfg.rescan or not self.launcher.has_cache(cfg.volume)
        try:
            live = self.launcher.launch(cfg)
        except (LaunchError, OSError) as e:
            self.start.open([str(e)])
            return
        self.source.reset(live, speed=1000.0 / max(cfg.pace_ms, 1))
        self.view.notice = (f"Scanning {cfg.volume}… (a big disk takes a few seconds)" if scanning
                            else f"Loading the saved scan of {cfg.volume}…")
        self._reported = False
        self._exited_for = 0.0

    def update(self, dt: float, state: State, epochs: list) -> None:
        if self._pending is not None:
            self._pending_frames -= 1
            if self._pending_frames <= 0:
                cfg, self._pending = self._pending, None
                self._launch(cfg)
            return
        code = self.launcher.status()
        if code is not None and not self._reported:
            self._exited_for += dt
            if code != 0:
                self._fail(f"mft-tree stopped with an error (exit code {code}):")
            elif self.source.run is not None:
                self._reported = True   # a normal end; the playback continues
            elif self._exited_for > NO_RUN_GRACE:
                self._fail("mft-tree ended without starting a run:")
        finished = state == State.FINISHED or (code is not None and self._reported)
        self.view.hint = "Press N for a new run" if finished and not self.view.menu_open else ""

    def _fail(self, headline: str) -> None:
        self._reported = True
        self.launcher.stop_tracking()
        self.start.open([headline, *self.launcher.log_tail()])
