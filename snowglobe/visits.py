"""Counts how often the swarm visited each file; the town lights up windows accordingly."""

from __future__ import annotations

import numpy as np

import mftview

from .layers import Layer
from .source import Run, State


class Visits:
    def __init__(self, n: int):
        self.counts = np.zeros(n, dtype=np.float32)

    def add(self, epochs: list) -> np.ndarray:
        """Counts the epochs' visits; returns the records whose count changed."""
        if not epochs:
            return np.empty(0, dtype=np.int64)
        files = np.concatenate([e.file for e in epochs]).astype(np.int64)
        files = files[(files != mftview.NONE) & (files < self.counts.size)]
        np.add.at(self.counts, files, 1.0)
        return np.unique(files)


class VisitsLayer(Layer):
    """Feeds visit counts to the town's window lights."""

    def __init__(self, town):
        self.town = town
        self.visits = Visits(0)

    def on_run(self, run: Run) -> None:
        self.visits = Visits(int(run.layout.n))

    def update(self, dt: float, state: State, epochs: list) -> None:
        changed = self.visits.add(epochs)
        if changed.size:
            self.town.set_visits(changed, self.visits.counts[changed])
