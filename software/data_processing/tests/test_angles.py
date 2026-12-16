"""Joint-angle math: hand-checked cases, then a full round trip.

World axes in the hand-checked cases: x = person's right, y = forward, z = up.
"""

import itertools

import numpy as np
import pytest

from modurehab_motion import angles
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


# ---- round trip: joints -> arm geometry -> joints ----------------------------

GRID = list(itertools.product(
    [0, 35, 70],            # shoulder_flex
    [0, 30],                # shoulder_abd
    [10, 60, 120],          # elbow_flex
    [-70, 0, 60],           # forearm_rot
    [-50, 0, 40],           # wrist_flex
    [-15, 20],              # wrist_dev
))


@pytest.mark.parametrize("side", ["right", "left"])
def test_forward_kinematics_round_trip(side):
    """Known joint angles -> 3D arm directions -> the same angles back."""
    frame = angles.body_frame(RIGHT, UP, side)
    names = ["shoulder_flex", "shoulder_abd", "elbow_flex", "forearm_rot", "wrist_flex", "wrist_dev"]
    for values in GRID:
        expected = dict(zip(names, values))
        pts = arm_points(expected, frame, side)
        got = {}
        got["shoulder_flex"], got["shoulder_abd"] = angles.shoulder_angles(pts.d_upper, frame)
        got["elbow_flex"] = angles.elbow_flexion(pts.d_upper, pts.d_forearm)
        got["forearm_rot"] = angles.forearm_rotation(
            pts.d_upper, pts.d_forearm, pts.palm_normal, frame, side)
        h, a, n = angles.hand_frame(pts.wrist, pts.index_mcp, pts.middle_mcp, pts.pinky_mcp, side)
        got["wrist_flex"], got["wrist_dev"] = angles.wrist_angles(pts.d_forearm, h, a, n)
        for name in names:
            assert got[name] == pytest.approx(expected[name], abs=1e-6), (name, expected)
