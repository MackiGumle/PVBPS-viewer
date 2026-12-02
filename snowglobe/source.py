"""The only module that talks to mft-tree: follows DIR/current, reads epochs through mftview and
releases them at a watchable pace."""

from __future__ import annotations

import os
from collections import deque
from dataclasses import dataclass
from enum import Enum

import mftview
import numpy as np


class State(Enum):
    WAITING = "waiting"    # no run published yet
    RUNNING = "running"
    STALLED = "stalled"    # running, but no heartbeat for a while
    FINISHED = "finished"  # run finished and every epoch has been played


def best_file(e) -> int | None:
    """The record of the fittest individual of an epoch that is on a file, if any."""
    ok = e.file != mftview.NONE
    if not ok.any():
        return None
    return int(e.file[int(np.argmax(np.where(ok, e.fitness, -np.inf)))])


@dataclass
class Run:
    run_id: str
    layout: mftview.Layout
    live: mftview.Live


class RunSource:
    """Polls the live directory. Epochs are queued as they are published and released at
    `speed` epochs per second, so a run that finishes in a second still plays for a while.
    If the backlog grows beyond `max_lag` seconds of playback (and beyond the ring size, so a
    freshly opened run always plays everything the ring still holds), old epochs are skipped."""

    def __init__(self, live_dir: str, speed: float = 20.0, stall_after: float = 2.0,
                 poll_every: float = 0.5, max_lag: float = 10.0, keep_ring: bool = True):
        self.keep_ring = keep_ring
        self.live_dir = live_dir
        self.speed = speed
        self.stall_after = stall_after
        self.poll_every = poll_every
        self.max_lag = max_lag
        self.run: Run | None = None
        self.state = State.WAITING
        self._queue: deque = deque()
        self._since = 0
        self._credit = 0.0
        self._poll_timer = 0.0
        self.last_played = None  # the most recently released epoch

    def reset(self, live_dir: str, speed: float | None = None) -> None:
        """Follow another live directory (a new launch); back to WAITING until it publishes."""
        old, self.run = self.run, None
        self.live_dir = live_dir
        if speed is not None:
            self.speed = speed
        self._queue.clear()
        self._since = 0
        self._credit = 0.0
        self._poll_timer = 0.0
        self.last_played = None
        self.state = State.WAITING
        self._release(old)

    @staticmethod
    def _release(run: Run | None) -> None:
        """Unmaps a run's files so mft-tree can delete them."""
        if run is None:
            return
        for f in (run.layout, run.live):
            try:
                f.close()
            except (BufferError, ValueError):
                pass  # a view is still referenced somewhere; GC will release it

    def _current(self) -> str | None:
        if not os.path.exists(os.path.join(self.live_dir, "current")):
            return None
        try:
            return mftview.current_run(self.live_dir)
        except (OSError, TimeoutError):
            return None

    def _open(self, run_id: str) -> None:
        old = self.run
        layout, live = mftview.open_current(self.live_dir)
        self.run = Run(f"{live.run_id:016x}", layout, live)
        self._queue.clear()
        self._since = 0
        self._credit = 0.0
        self.last_played = None
        self._release(old)

    def poll(self, dt: float) -> tuple[bool, list]:
        """Advances by `dt` seconds. Returns (a new run was opened, epochs released now)."""
        new_run = False
        self._poll_timer -= dt
        if self._poll_timer <= 0 or self.run is None:
            self._poll_timer = self.poll_every
            current = self._current()
            if current is not None and (self.run is None or current != self.run.run_id):
                try:
                    self._open(current)
                    new_run = True
                except (OSError, mftview.FormatError):
                    pass  # files still being written or replaced; try again next poll

        if self.run is None:
            self.state = State.WAITING
            return new_run, []

        live = self.run.live
        epochs, self._since = live.read(self._since)
        n = self.run.layout.n
        for e in epochs:  # never trust another process's indices: unknown records become NONE
            bad = (e.file >= n) & (e.file != mftview.NONE)
            if bad.any():
                e.file = np.where(bad, np.uint32(mftview.NONE), e.file).astype(np.uint32)
        self._queue.extend(epochs)
        max_backlog = max(1, int(self.max_lag * self.speed), live.k if self.keep_ring else 0)
        while len(self._queue) > max_backlog:
            self._queue.popleft()

        self._credit = min(self._credit + dt * self.speed, float(len(self._queue)))
        released = []
        while self._credit >= 1.0 and self._queue:
            released.append(self._queue.popleft())
            self._credit -= 1.0
        if released:
            self.last_played = released[-1]

        if live.finished and not self._queue:
            self.state = State.FINISHED
        elif not live.finished and live.heartbeat_age > self.stall_after:
            self.state = State.STALLED
        else:
            self.state = State.RUNNING
        return new_run, released

    @property
    def backlog(self) -> int:
        return len(self._queue)
