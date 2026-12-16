"""Smoothing filters for noisy joint angles.

The One Euro filter (Casiez et al., CHI 2012) smooths strongly while the arm is
still (removing jitter) and lightly while it moves fast (avoiding lag).
"""

from __future__ import annotations

import math


def _alpha(cutoff_hz: float, dt_s: float) -> float:
    tau = 1.0 / (2 * math.pi * cutoff_hz)
    return 1.0 / (1.0 + tau / dt_s)


class OneEuroFilter:
    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.02, d_cutoff: float = 1.0):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.reset()

    def reset(self) -> None:
        self._x: float | None = None
        self._dx = 0.0
        self._t: float | None = None

    def __call__(self, value: float, t_s: float) -> float:
        if self._x is None or self._t is None:
            self._x, self._t = value, t_s
            return value
        if t_s <= self._t:  # repeated or out-of-order timestamp
            return self._x
        dt = t_s - self._t
        self._t = t_s
        dx = (value - self._x) / dt
        self._dx += _alpha(self.d_cutoff, dt) * (dx - self._dx)
        cutoff = self.min_cutoff + self.beta * abs(self._dx)
        self._x += _alpha(cutoff, dt) * (value - self._x)
        return self._x


class JointSmoother:
    """One filter per joint. Joints absent from an update keep their state."""

    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.02):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self._filters: dict[str, OneEuroFilter] = {}

    def update(self, joints: dict[str, float], t_s: float) -> dict[str, float]:
        out = {}
        for name, value in joints.items():
            f = self._filters.setdefault(name, OneEuroFilter(self.min_cutoff, self.beta))
            out[name] = f(value, t_s)
        return out

    def reset(self) -> None:
        self._filters.clear()
