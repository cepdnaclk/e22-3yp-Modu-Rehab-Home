"""Pose message format shared by every pose source.

See docs/design/motion-protocol.md for the full contract.
"""

from __future__ import annotations

import math
import time
from typing import Mapping

PROTOCOL_VERSION = 1

JOINTS: tuple[str, ...] = (
    "shoulder_flex",
    "shoulder_abd",
    "elbow_flex",
    "forearm_rot",
    "wrist_flex",
    "wrist_dev",
)

# Accepted range per joint in degrees: (minimum, maximum).
JOINT_LIMITS: dict[str, tuple[float, float]] = {
    "shoulder_flex": (-60.0, 180.0),
    "shoulder_abd": (-30.0, 180.0),
    "elbow_flex": (-10.0, 150.0),
    "forearm_rot": (-90.0, 90.0),
    "wrist_flex": (-80.0, 90.0),
    "wrist_dev": (-25.0, 40.0),
}

# Joint values in the neutral calibration pose: upper arm vertical at the
# side, elbow at 90 degrees, forearm forward, thumb up, wrist straight.
NEUTRAL_POSE: dict[str, float] = {
    "shoulder_flex": 0.0,
    "shoulder_abd": 0.0,
    "elbow_flex": 90.0,
    "forearm_rot": 0.0,
    "wrist_flex": 0.0,
    "wrist_dev": 0.0,
}

SOURCES = ("camera", "sensors", "demo", "replay")
SIDES = ("right", "left")


def now_ms() -> int:
    return int(time.time() * 1000)


def clamp_joints(joints: Mapping[str, float]) -> dict[str, float]:
    """Clamp each known joint to its accepted range and drop invalid values."""
    clamped: dict[str, float] = {}
    for name, value in joints.items():
        if name not in JOINT_LIMITS or value is None:
            continue
        value = float(value)
        if not math.isfinite(value):
            continue
        low, high = JOINT_LIMITS[name]
        clamped[name] = min(max(value, low), high)
    return clamped


def make_pose_message(
    source: str,
    session: str,
    side: str,
    joints: Mapping[str, float],
    quality: Mapping[str, float] | None = None,
    signals: Mapping[str, float | None] | None = None,
    t_ms: int | None = None,
) -> dict:
    message = {
        "type": "pose",
        "v": PROTOCOL_VERSION,
        "source": source,
        "session": session,
        "side": side,
        "t_ms": now_ms() if t_ms is None else int(t_ms),
        "joints": {k: round(v, 2) for k, v in clamp_joints(joints).items()},
    }
    if quality:
        message["quality"] = {
            k: round(min(max(float(v), 0.0), 1.0), 3)
            for k, v in quality.items()
            if k in JOINT_LIMITS
        }
    if signals:
        message["signals"] = {k: v for k, v in signals.items() if v is not None}
    validate_pose_message(message)
    return message


def validate_pose_message(message: Mapping) -> None:
    """Raise ValueError when a message breaks the v1 contract."""
    if message.get("type") != "pose":
        raise ValueError("type must be 'pose'")
    if message.get("v") != PROTOCOL_VERSION:
        raise ValueError(f"unsupported protocol version {message.get('v')!r}")
    if message.get("source") not in SOURCES:
        raise ValueError(f"unknown source {message.get('source')!r}")
    if message.get("side") not in SIDES:
        raise ValueError(f"side must be one of {SIDES}")
    if not isinstance(message.get("session"), str) or not message["session"]:
        raise ValueError("session must be a non-empty string")
    if not isinstance(message.get("t_ms"), int):
        raise ValueError("t_ms must be an integer")
    joints = message.get("joints")
    if not isinstance(joints, Mapping):
        raise ValueError("joints must be an object")
    for name, value in joints.items():
        if name not in JOINT_LIMITS:
            raise ValueError(f"unknown joint {name!r}")
        low, high = JOINT_LIMITS[name]
        if not isinstance(value, (int, float)) or not low <= value <= high:
            raise ValueError(f"{name}={value!r} outside {low}..{high}")
