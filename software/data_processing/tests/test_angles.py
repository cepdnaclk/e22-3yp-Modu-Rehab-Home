"""Joint-angle math: hand-checked cases, then full round trips.

World axes in the hand-checked cases: x = person's right, y = forward, z = up.
"""

import itertools

import numpy as np
import pytest

from modurehab_motion import angles
from modurehab_motion.camera_model import POSE, compute_camera_joints, pick_hand
from modurehab_motion.kinematics import arm_points

RIGHT, FWD, UP = np.eye(3)
FRAME_R = angles.body_frame(RIGHT, UP, "right")
FRAME_L = angles.body_frame(RIGHT, UP, "left")


def test_body_frame_forward_is_forward():
    assert np.allclose(FRAME_R.forward, FWD)
    assert np.allclose(FRAME_R.lateral, RIGHT)
    assert np.allclose(FRAME_L.lateral, -RIGHT)


@pytest.mark.parametrize("d_upper, flex, abd", [
    (-UP, 0, 0),             # hanging
    (FWD, 90, 0),            # raised forward
    (UP, 180, 180),          # overhead
    (RIGHT, 0, 90),          # raised sideways
    (-FWD, -90, 0),          # raised backward (extension)
])
def test_shoulder_angles_right(d_upper, flex, abd):
    f, a = angles.shoulder_angles(d_upper, FRAME_R)
    assert f == pytest.approx(flex, abs=1e-6)
    if abs(flex) != 180:
        assert a == pytest.approx(abd, abs=1e-6)


def test_left_arm_abduction_is_to_the_left():
    _, abd = angles.shoulder_angles(-RIGHT, FRAME_L)
    assert abd == pytest.approx(90)


@pytest.mark.parametrize("d_forearm, expected", [(-UP, 0), (FWD, 90), (UP, 180)])
def test_elbow_flexion(d_forearm, expected):
    assert angles.elbow_flexion(-UP, d_forearm) == pytest.approx(expected)


def test_right_hand_stop_gesture_palm_faces_forward():
    # Right hand, fingers up, palm forward: thumb (index side) points left.
    wrist = np.zeros(3)
    middle = UP * 0.09
    index = middle - RIGHT * 0.02
    pinky = middle + RIGHT * 0.04
    h, a, n = angles.hand_frame(wrist, index, middle, pinky, "right")
    assert np.allclose(h, UP) and np.allclose(a, -RIGHT) and np.allclose(n, FWD)


def test_left_hand_stop_gesture_palm_faces_forward():
    wrist = np.zeros(3)
    middle = UP * 0.09
    index = middle + RIGHT * 0.02  # left hand: thumb side points right
    pinky = middle - RIGHT * 0.04
    _, _, n = angles.hand_frame(wrist, index, middle, pinky, "left")
    assert np.allclose(n, FWD)


def test_wrist_flexion_sign():
    # Forearm vertical, palm forward. Bending the hand forward (toward the
    # palm) is flexion: positive.
    t = np.radians(30)
    h = np.cos(t) * UP + np.sin(t) * FWD
    n = -np.sin(t) * UP + np.cos(t) * FWD
    a = -RIGHT
    flex, dev = angles.wrist_angles(UP, h, a, n)
    assert flex == pytest.approx(30) and dev == pytest.approx(0, abs=1e-9)


def test_ulnar_deviation_is_positive():
    # Right hand, fingers up, palm forward: thumb points left, so tilting
    # the fingers to the right (toward the little finger) is ulnar.
    t = np.radians(20)
    h = np.cos(t) * UP + np.sin(t) * RIGHT
    a = -(np.cos(t) * RIGHT - np.sin(t) * UP)
    flex, dev = angles.wrist_angles(UP, h, a, FWD)
    assert dev == pytest.approx(20) and flex == pytest.approx(0, abs=1e-9)


@pytest.mark.parametrize("side, palm, expected", [
    ("right", -RIGHT, 0),     # thumb up, palm facing the body
    ("right", UP, 90),        # palm up = supination
    ("right", -UP, -90),      # palm down = pronation
    ("left", RIGHT, 0),
    ("left", UP, 90),
    ("left", -UP, -90),
])
def test_forearm_rotation_at_elbow_90(side, palm, expected):
    frame = FRAME_R if side == "right" else FRAME_L
    rot = angles.forearm_rotation(-UP, FWD, palm, frame, side)
    assert rot == pytest.approx(expected, abs=1e-6)


def test_anatomical_position_is_supinated():
    # Arm hanging straight, palm facing forward.
    rot = angles.forearm_rotation(-UP, -UP, FWD, FRAME_R, "right")
    assert rot == pytest.approx(90)


# ---- round trip: joints -> synthetic camera landmarks -> joints -------------

def random_rotation(seed):
    rng = np.random.default_rng(seed)
    q, _ = np.linalg.qr(rng.normal(size=(3, 3)))
    return q * np.sign(np.linalg.det(q))  # proper rotation (det = +1)


def synthetic_landmarks(joints, side, rotation):
    """Build MediaPipe-like world landmarks seen by a camera at any angle."""
    frame = angles.body_frame(RIGHT, UP, side)
    sx = 1.0 if side == "right" else -1.0
    shoulder = 0.2 * sx * RIGHT + 0.5 * UP
    pts = arm_points(joints, frame, side, shoulder=shoulder)

    pose = np.zeros((33, 3))
    pose[POSE["right_shoulder"]] = 0.2 * RIGHT + 0.5 * UP
    pose[POSE["left_shoulder"]] = -0.2 * RIGHT + 0.5 * UP
    pose[POSE["right_hip"]] = 0.12 * RIGHT
    pose[POSE["left_hip"]] = -0.12 * RIGHT
    other = "left" if side == "right" else "right"
    pose[POSE[f"{other}_elbow"]] = pose[POSE[f"{other}_shoulder"]] - 0.3 * UP
    pose[POSE[f"{other}_wrist"]] = pose[POSE[f"{other}_shoulder"]] - 0.55 * UP
    pose[POSE[f"{side}_elbow"]] = pts.elbow
    pose[POSE[f"{side}_wrist"]] = pts.wrist

    hand = np.zeros((21, 3))
    hand[0], hand[5], hand[9], hand[17] = pts.wrist, pts.index_mcp, pts.middle_mcp, pts.pinky_mcp
    hand -= hand[[0, 5, 9, 17]].mean(axis=0)  # hand landmarks use their own origin

    return pose @ rotation.T, hand @ rotation.T


GRID = list(itertools.product(
    [0, 35, 70],            # shoulder_flex
    [0, 30],                # shoulder_abd
    [10, 60, 120],          # elbow_flex
    [-70, 0, 60],           # forearm_rot
    [-50, 0, 40],           # wrist_flex
    [-15, 20],              # wrist_dev
))


@pytest.mark.parametrize("side", ["right", "left"])
def test_camera_round_trip(side):
    names = ["shoulder_flex", "shoulder_abd", "elbow_flex", "forearm_rot", "wrist_flex", "wrist_dev"]
    for i, values in enumerate(GRID):
        expected = dict(zip(names, values))
        pose, hand = synthetic_landmarks(expected, side, random_rotation(i))
        joints, quality = compute_camera_joints(pose, np.ones(33), hand, side)
        for name in names:
            assert joints[name] == pytest.approx(expected[name], abs=1e-6), (name, expected)
        assert quality["elbow_flex"] == 1.0


def test_missing_hand_gives_arm_only():
    pose, _ = synthetic_landmarks({"elbow_flex": 45}, "right", np.eye(3))
    joints, quality = compute_camera_joints(pose, np.ones(33), None, "right")
    assert joints["elbow_flex"] == pytest.approx(45)
    assert "wrist_flex" not in joints and quality["wrist_flex"] == 0.0


def test_low_visibility_lowers_quality():
    pose, hand = synthetic_landmarks({"elbow_flex": 45}, "right", np.eye(3))
    vis = np.ones(33)
    vis[POSE["right_wrist"]] = 0.2
    _, quality = compute_camera_joints(pose, vis, hand, "right")
    assert quality["elbow_flex"] == pytest.approx(0.2)


def test_upper_body_only_uses_camera_up():
    # Hips hidden: the body's "up" is assumed to be the camera's up (-y).
    pose, hand = synthetic_landmarks({"elbow_flex": 90, "shoulder_flex": 30}, "right", np.eye(3))
    # Convert to MediaPipe axes: x right, y down, z away from the camera
    # (the person faces the camera, so their forward is -z).
    to_mp = np.array([[-1, 0, 0], [0, 0, -1], [0, -1, 0]], dtype=float)
    vis = np.ones(33)
    vis[POSE["left_hip"]] = vis[POSE["right_hip"]] = 0.1
    joints, _ = compute_camera_joints(pose @ to_mp.T, vis, hand @ to_mp.T, "right")
    assert joints["shoulder_flex"] == pytest.approx(30, abs=1e-6)
    assert joints["elbow_flex"] == pytest.approx(90, abs=1e-6)


def test_pick_hand_uses_position_and_handedness():
    wrist = (0.50, 0.60)
    hands = [(0.52, 0.61), (0.30, 0.60)]
    assert pick_hand(wrist, hands) == 0
    # The nearest hand is labelled Left: never use it for the right arm.
    assert pick_hand(wrist, hands, hand_labels=["Left", "Right"], side="right") is None
    assert pick_hand(wrist, hands, hand_labels=["Right", "Left"], side="right") == 0
    assert pick_hand(wrist, [(0.9, 0.9)]) is None  # too far away
