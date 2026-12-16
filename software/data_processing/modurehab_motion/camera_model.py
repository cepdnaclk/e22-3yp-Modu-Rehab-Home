"""Camera landmarks -> joint angles (no MediaPipe import, so it is testable).

Inputs are MediaPipe *world* landmarks (metres, camera-aligned axes):
    pose: 33 x 3 array + 33 visibilities
    hand: 21 x 3 array (or None when no matching hand was found)
"""

from __future__ import annotations

import math

import numpy as np

from . import angles

# MediaPipe Pose landmark indices.
POSE = {
    "left_shoulder": 11, "right_shoulder": 12,
    "left_elbow": 13, "right_elbow": 14,
    "left_wrist": 15, "right_wrist": 16,
    "left_hip": 23, "right_hip": 24,
}
# MediaPipe Hand landmark indices.
HAND_WRIST, HAND_INDEX_MCP, HAND_MIDDLE_MCP, HAND_PINKY_MCP = 0, 5, 9, 17

# MediaPipe image/world axes: +y points down, so "up" in the camera is -y.
CAMERA_UP = np.array([0.0, -1.0, 0.0])


def probability(score: float | None) -> float:
    """Visibility can be a probability or a logit depending on the model."""
    if score is None or not math.isfinite(score):
        return 0.0
    if 0.0 <= score <= 1.0:
        return float(score)
    return 1.0 / (1.0 + math.exp(-score))


def compute_camera_joints(
    pose: np.ndarray,
    visibility: np.ndarray,
    hand: np.ndarray | None,
    side: str,
    hand_score: float = 1.0,
) -> tuple[dict[str, float], dict[str, float]]:
    """Return (joints, quality) for the tracked arm.

    Joints that cannot be computed are left out; their quality is 0.
    """
    pose = np.asarray(pose, dtype=float)
    vis = [probability(v) for v in visibility]
    p = POSE
    sh, el, wr = (p[f"{side}_shoulder"], p[f"{side}_elbow"], p[f"{side}_wrist"])

    joints: dict[str, float] = {}
    quality = {k: 0.0 for k in ("shoulder_flex", "shoulder_abd", "elbow_flex",
                                "forearm_rot", "wrist_flex", "wrist_dev")}

    l_sh, r_sh = pose[p["left_shoulder"]], pose[p["right_shoulder"]]
    hips_visible = min(vis[p["left_hip"]], vis[p["right_hip"]]) > 0.5
    if hips_visible:
        up = (l_sh + r_sh) / 2 - (pose[p["left_hip"]] + pose[p["right_hip"]]) / 2
    else:  # upper body only in view: assume the person sits upright
        up = CAMERA_UP
    try:
        frame = angles.body_frame(r_sh - l_sh, up, side)
        d_upper = angles.normalize(pose[el] - pose[sh])
        d_forearm = angles.normalize(pose[wr] - pose[el])
    except ValueError:
        return joints, quality

    torso_q = min(vis[p["left_shoulder"]], vis[p["right_shoulder"]])
    arm_q = min(vis[sh], vis[el])
    forearm_q = min(vis[el], vis[wr])

    flex, abd = angles.shoulder_angles(d_upper, frame)
    joints["shoulder_flex"], joints["shoulder_abd"] = flex, abd
    quality["shoulder_flex"] = quality["shoulder_abd"] = min(torso_q, arm_q) * (
        1.0 if hips_visible else 0.8)

    joints["elbow_flex"] = angles.elbow_flexion(d_upper, d_forearm)
    quality["elbow_flex"] = min(arm_q, forearm_q)

    if hand is not None:
        hand = np.asarray(hand, dtype=float)
        try:
            h, a, n = angles.hand_frame(hand[HAND_WRIST], hand[HAND_INDEX_MCP],
                                        hand[HAND_MIDDLE_MCP], hand[HAND_PINKY_MCP], side)
        except ValueError:
            return joints, quality
        wflex, wdev = angles.wrist_angles(d_forearm, h, a, n)
        joints["wrist_flex"], joints["wrist_dev"] = wflex, wdev
        quality["wrist_flex"] = quality["wrist_dev"] = min(forearm_q, hand_score)

        rot = angles.forearm_rotation(d_upper, d_forearm, n, frame, side)
        if rot is not None:
            joints["forearm_rot"] = rot
            # A single camera sees palm orientation poorly; never fully trust it.
            quality["forearm_rot"] = 0.6 * min(forearm_q, hand_score)

    return joints, quality


def pick_hand(
    pose_image_wrist: tuple[float, float],
    hands_image_wrists: list[tuple[float, float]],
    max_distance: float = 0.12,
    hand_labels: list[str | None] | None = None,
    side: str | None = None,
) -> int | None:
    """Index of the detected hand that belongs to the tracked arm, or None.

    The hand must (1) carry the tracked side's handedness label, when labels
    are given, and (2) have its wrist nearest the pose's wrist, in normalised
    image coordinates. The label check stops the other hand being used when
    the pose model misplaces the wrist (for example under a brace).
    MediaPipe labels refer to the person's own hands for an unmirrored image.
    """
    best, best_d = None, max_distance
    for i, (x, y) in enumerate(hands_image_wrists):
        if hand_labels and side and hand_labels[i] and hand_labels[i].lower() != side:
            continue
        d = math.hypot(x - pose_image_wrist[0], y - pose_image_wrist[1])
        if d < best_d:
            best, best_d = i, d
    return best
