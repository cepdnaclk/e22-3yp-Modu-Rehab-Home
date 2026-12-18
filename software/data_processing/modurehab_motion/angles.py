"""Joint-angle geometry shared by the sensor pose source and the tests.

Every function works on 3D direction vectors, so it does not matter whether
the vectors came from IMU orientations or from synthetic data.

Body frame used throughout (all unit vectors):
    up       - from the hips toward the shoulders
    forward  - the direction the chest faces
    lateral  - away from the body on the tracked arm's side
               (the person's right for a right arm, left for a left arm)

Segment directions:
    d_upper   - shoulder -> elbow
    d_forearm - elbow -> wrist
Hand frame (from hand landmarks or the forearm IMU):
    h - wrist -> middle-finger knuckle
    a - across the palm toward the thumb (radial)
    n - out of the palm (palmar normal)
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

EPS = 1e-9


def normalize(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    norm = np.linalg.norm(v)
    if norm < EPS:
        raise ValueError("cannot normalize a zero-length vector")
    return v / norm


def side_sign(side: str) -> float:
    """+1 for a right arm, -1 for a left arm."""
    if side not in ("right", "left"):
        raise ValueError("side must be 'right' or 'left'")
    return 1.0 if side == "right" else -1.0


def angle_between(a: np.ndarray, b: np.ndarray) -> float:
    """Unsigned angle between two vectors, in degrees."""
    a, b = normalize(a), normalize(b)
    return float(np.degrees(np.arccos(np.clip(np.dot(a, b), -1.0, 1.0))))


def reject(v: np.ndarray, axis: np.ndarray) -> np.ndarray:
    """Remove the component of v along a unit axis."""
    return v - np.dot(v, axis) * axis


@dataclass(frozen=True)
class BodyFrame:
    up: np.ndarray
    forward: np.ndarray
    lateral: np.ndarray  # outward on the tracked side
    right: np.ndarray  # the person's right


def body_frame(person_right: np.ndarray, up: np.ndarray, side: str) -> BodyFrame:
    """Build an orthonormal body frame from a right-pointing and an up vector."""
    right = normalize(person_right)
    up = normalize(reject(np.asarray(up, dtype=float), right))
    # right x up points backward, so up x right points forward.
    forward = normalize(np.cross(up, right))
    return BodyFrame(up=up, forward=forward, lateral=side_sign(side) * right, right=right)


def shoulder_angles(d_upper: np.ndarray, frame: BodyFrame) -> tuple[float, float]:
    """Shoulder flexion and abduction from the upper-arm direction.

    Flexion is the elevation seen from the side (sagittal plane); abduction is
    the elevation seen from the front (frontal plane). Both are 0 when the arm
    hangs straight down.
    """
    d = normalize(d_upper)
    # "0.0 -" turns -0.0 into +0.0; atan2(0, -0.0) would give 180 degrees.
    down = 0.0 - float(np.dot(d, frame.up))
    flex = np.degrees(np.arctan2(float(np.dot(d, frame.forward)), down))
    abd = np.degrees(np.arctan2(float(np.dot(d, frame.lateral)), down))
    return float(flex), float(abd)


def upper_arm_direction(flex_deg: float, abd_deg: float, frame: BodyFrame) -> np.ndarray:
    """Inverse of shoulder_angles (used by tests and the demo source)."""
    f, a = np.radians(flex_deg), np.radians(abd_deg)
    d = (
        np.sin(a) * np.cos(f) * frame.lateral
        - np.cos(a) * np.cos(f) * frame.up
        + np.sin(f) * np.cos(a) * frame.forward
    )
    return normalize(d)


def elbow_flexion(d_upper: np.ndarray, d_forearm: np.ndarray) -> float:
    """0 degrees when the arm is straight, increasing as the elbow bends."""
    return angle_between(d_upper, d_forearm)


def hand_frame(
    wrist: np.ndarray, index_mcp: np.ndarray, middle_mcp: np.ndarray,
    pinky_mcp: np.ndarray, side: str,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (h, a, n) from four hand landmarks.

    For a right hand, (index - pinky) x (wrist -> middle) points out of the
    palm. Check: right hand, fingers up, palm facing forward ("stop" gesture):
    the thumb points to the person's left, and left x up = forward = palm.
    A left hand is the mirror image, so its cross product is negated.
    """
    h = normalize(np.asarray(middle_mcp, float) - np.asarray(wrist, float))
    a = normalize(reject(np.asarray(index_mcp, float) - np.asarray(pinky_mcp, float), h))
    n = side_sign(side) * np.cross(a, h)
    return h, a, normalize(n)


def wrist_angles(d_forearm: np.ndarray, h: np.ndarray, a: np.ndarray,
                 n: np.ndarray) -> tuple[float, float]:
    """Wrist flexion (+toward palm) and deviation (+ulnar) in degrees.

    The hand is described as flexion first, then deviation within the palm
    plane. Seen from the hand: the forearm leans toward the back of the hand by
    the flexion angle, and toward the thumb side by the deviation angle.
    """
    f = normalize(d_forearm)
    fh, fa, fn = float(np.dot(f, h)), float(np.dot(f, a)), float(np.dot(f, n))
    flex = np.degrees(np.arctan2(-fn, np.hypot(fh, fa)))
    dev = np.degrees(np.arctan2(fa, fh))
    return float(flex), float(dev)


def forearm_rotation(
    d_upper: np.ndarray, d_forearm: np.ndarray, palm_normal: np.ndarray,
    frame: BodyFrame, side: str,
) -> float | None:
    """Pronation (-) / supination (+) in degrees, or None if undefined.

    The reference "up" direction around the forearm axis comes from the upper
    arm when the elbow is bent and from the chest's forward direction when the
    elbow is straight. Neutral (0) is the palm facing the body with the thumb
    up; supination turns the palm upward.
    """
    f = normalize(d_forearm)
    flex = elbow_flexion(d_upper, d_forearm)
    weight = float(np.clip((flex - 20.0) / 30.0, 0.0, 1.0))
    ref = weight * reject(-normalize(d_upper), f) + (1 - weight) * reject(frame.forward, f)
    if np.linalg.norm(ref) < 0.2:
        ref = reject(frame.up, f)
    if np.linalg.norm(ref) < 0.2:
        return None
    ref = normalize(ref)
    medial = -side_sign(side) * np.cross(f, ref)
    n = reject(np.asarray(palm_normal, float), f)
    if np.linalg.norm(n) < 0.2:
        return None
    return float(np.degrees(np.arctan2(np.dot(n, ref), np.dot(n, medial))))
