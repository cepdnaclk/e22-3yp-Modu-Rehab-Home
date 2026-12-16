"""Forward kinematics: joint angles -> 3D arm and hand points.

This is the reverse of the angle calculations. It is used to

* generate synthetic camera landmarks with known angles for the tests, and
* generate realistic IMU readings for the sensor-pipeline tests.

The elbow always bends the forearm toward the chest's forward direction
(no humeral rotation), which matches the 3D viewer.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .angles import BodyFrame, normalize, reject, side_sign, upper_arm_direction


def rotate(v: np.ndarray, axis: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rodrigues rotation of v about a unit axis (right-hand rule)."""
    k = normalize(axis)
    t = np.radians(angle_deg)
    return v * np.cos(t) + np.cross(k, v) * np.sin(t) + k * np.dot(k, v) * (1 - np.cos(t))


@dataclass
class ArmPoints:
    shoulder: np.ndarray
    elbow: np.ndarray
    wrist: np.ndarray
    index_mcp: np.ndarray
    middle_mcp: np.ndarray
    pinky_mcp: np.ndarray
    d_upper: np.ndarray
    d_forearm: np.ndarray
    hand_dir: np.ndarray
    radial: np.ndarray
    palm_normal: np.ndarray


def flexion_axis(d_upper: np.ndarray, frame: BodyFrame) -> np.ndarray:
    axis = np.cross(d_upper, frame.forward)
    if np.linalg.norm(axis) < 1e-3:  # arm pointing straight forward/backward
        return frame.right
    return normalize(axis)


def arm_points(
    joints: dict[str, float], frame: BodyFrame, side: str,
    shoulder: np.ndarray | None = None,
    upper_len: float = 0.30, forearm_len: float = 0.26, palm_len: float = 0.09,
) -> ArmPoints:
    s = side_sign(side)
    shoulder = np.zeros(3) if shoulder is None else np.asarray(shoulder, float)

    d_u = upper_arm_direction(joints.get("shoulder_flex", 0.0),
                              joints.get("shoulder_abd", 0.0), frame)
    d_f = normalize(rotate(d_u, flexion_axis(d_u, frame), joints.get("elbow_flex", 0.0)))

    # Palm normal from forearm rotation, using the same reference as
    # angles.forearm_rotation (neutral = palm facing the body).
    flex = joints.get("elbow_flex", 0.0)
    w = float(np.clip((flex - 20.0) / 30.0, 0.0, 1.0))
    ref = w * reject(-d_u, d_f) + (1 - w) * reject(frame.forward, d_f)
    if np.linalg.norm(ref) < 0.2:
        ref = reject(frame.up, d_f)
    ref = normalize(ref)
    medial = -s * np.cross(d_f, ref)
    rho = np.radians(joints.get("forearm_rot", 0.0))
    n0 = normalize(np.cos(rho) * medial + np.sin(rho) * ref)
    a0 = s * np.cross(d_f, n0)  # radial (thumb) direction with a straight wrist

    # Wrist: flexion turns the hand toward the palm, ulnar deviation turns it
    # away from the thumb.
    h = rotate(d_f, np.cross(d_f, n0), joints.get("wrist_flex", 0.0))
    n = rotate(n0, np.cross(d_f, n0), joints.get("wrist_flex", 0.0))
    # Rotating about (a x h) by +angle moves h toward -a, i.e. ulnar.
    h = rotate(h, np.cross(a0, h), joints.get("wrist_dev", 0.0))
    a = normalize(s * np.cross(h, n))
    h = normalize(h)

    elbow = shoulder + upper_len * d_u
    wrist = elbow + forearm_len * d_f
    middle = wrist + palm_len * h
    index = middle + 0.022 * a - 0.004 * h
    pinky = middle - 0.040 * a - 0.008 * h
    return ArmPoints(shoulder, elbow, wrist, index, middle, pinky,
                     d_u, d_f, h, a, n)
