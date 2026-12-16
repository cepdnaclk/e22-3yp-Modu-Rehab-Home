"""Calibration pose handling.

Every session starts with the person holding the neutral pose (upper arm at
the side, elbow at 90 degrees, forearm forward, thumb up, wrist straight).
Whatever the source measures during that hold is treated as the known neutral
angles, which removes camera-angle, body-shape and strap-placement offsets.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

from .protocol import NEUTRAL_POSE


class CalibrationError(RuntimeError):
    pass


class CalibrationSession:
    """Countdown, then collect samples for a fixed hold time."""

    def __init__(self, countdown_s: float = 3.0, hold_s: float = 2.0):
        self.countdown_s = countdown_s
        self.hold_s = hold_s
        self.state = "idle"
        self.samples: list[Any] = []
        self._start_t = 0.0

    def start(self, t_s: float) -> None:
        self.state = "countdown"
        self.samples = []
        self._start_t = t_s

    def update(self, t_s: float, sample: Any | None) -> str:
        if self.state in ("idle", "done"):
            return self.state
        elapsed = t_s - self._start_t
        if elapsed < self.countdown_s:
            self.state = "countdown"
        elif elapsed < self.countdown_s + self.hold_s:
            self.state = "collecting"
            if sample is not None:
                self.samples.append(sample)
        else:
            self.state = "done"
        return self.state

    def remaining_s(self, t_s: float) -> float:
        elapsed = t_s - self._start_t
        if self.state == "countdown":
            return max(0.0, self.countdown_s - elapsed)
        if self.state == "collecting":
            return max(0.0, self.countdown_s + self.hold_s - elapsed)
        return 0.0

    def status_text(self, t_s: float) -> str:
        if self.state == "countdown":
            return f"Get into the neutral pose... {math.ceil(self.remaining_s(t_s))}"
        if self.state == "collecting":
            return f"Hold still... {math.ceil(self.remaining_s(t_s))}"
        return ""

    def finish(self) -> None:
        self.state = "idle"


class JointOffsets:
    """Per-joint offsets: corrected = measured - offset."""

    def __init__(self, offsets: Mapping[str, float] | None = None):
        self.offsets = dict(offsets or {})

    @classmethod
    def from_samples(
        cls,
        samples: Sequence[Mapping[str, float]],
        reference: Mapping[str, float] = NEUTRAL_POSE,
        max_std_deg: float = 6.0,
        min_samples: int = 10,
    ) -> "JointOffsets":
        if len(samples) < min_samples:
            raise CalibrationError(
                f"only {len(samples)} usable samples; keep the arm in view and retry")
        offsets = {}
        for joint, ref_value in reference.items():
            values = np.array([s[joint] for s in samples if joint in s], dtype=float)
            if len(values) < min_samples:
                continue  # joint not measured by this source
            if values.std() > max_std_deg:
                raise CalibrationError(
                    f"{joint} moved too much ({values.std():.1f} deg); hold still and retry")
            offsets[joint] = float(values.mean() - ref_value)
        return cls(offsets)

    def apply(self, joints: Mapping[str, float]) -> dict[str, float]:
        return {k: v - self.offsets.get(k, 0.0) for k, v in joints.items()}

    def to_dict(self) -> dict[str, float]:
        return {k: round(v, 2) for k, v in self.offsets.items()}
