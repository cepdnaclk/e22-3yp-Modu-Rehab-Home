"""IMU fusion and the sensor -> joint-angle pipeline, using simulated sensors.

Simulated IMUs are built from the same forward kinematics as the viewer, so a
known arm pose must come back out of the pipeline as the same joint angles.
"""

import json

import numpy as np
import pytest

from modurehab_motion import angles
from modurehab_motion.fusion import MadgwickIMU, q_from_matrix, q_multiply, q_rotate
from modurehab_motion.kinematics import arm_points
from modurehab_motion.sensor_model import (
    CalibrationFailed, EncoderConfig, SensorJointEstimator,
)
from modurehab_motion.sources.sensors import FakeSerial, parse_packet

UP = np.array([0.0, 0.0, 1.0])


def sensor_rotation(x_axis, y_hint):
    """Sensor -> world rotation with sensor X along the limb segment."""
    x = x_axis / np.linalg.norm(x_axis)
    y = y_hint - np.dot(y_hint, x) * x
    y /= np.linalg.norm(y)
    return np.column_stack([x, y, np.cross(x, y)])


def sensor_rotation_xz(x_axis, z_hint):
    """Sensor -> world rotation with X along the segment and Z toward z_hint."""
    x = x_axis / np.linalg.norm(x_axis)
    z = z_hint - np.dot(z_hint, x) * x
    z /= np.linalg.norm(z)
    return np.column_stack([x, np.cross(z, x), z])


def imu_reading(rot, gyro=(0.0, 0.0, 0.0)):
    return [*(rot.T @ UP).tolist(), *gyro]


# ---- fusion -------------------------------------------------------------------

def test_madgwick_starts_from_gravity_tilt():
    rot = sensor_rotation(np.array([1.0, 0, 0]), np.array([0, 0.6, 0.8]))
    f = MadgwickIMU()
    q = f.update(rot.T @ UP, np.zeros(3), 0.02)
    assert np.allclose(q_rotate(q, rot.T @ UP), UP, atol=1e-6)


def test_madgwick_integrates_gyro_rotation():
    f = MadgwickIMU(beta=0.0)  # gyro only
    f.update([0, 0, 1], [0, 0, 0], 0.02)
    for _ in range(100):  # 90 deg/s about z for 1 s
        f.update([0, 0, 1], [0, 0, 90], 0.01)
    assert np.allclose(q_rotate(f.q, [1, 0, 0]), [0, 1, 0], atol=1e-3)


def test_madgwick_corrects_tilt_error():
    f = MadgwickIMU(beta=0.2)
    f.q = q_from_matrix(sensor_rotation(np.array([1.0, 0, 0.3]), np.array([0, 1.0, 0])))
    for _ in range(500):
        f.update([0, 0, 1], [0, 0, 0], 0.02)
    assert np.allclose(q_rotate(f.q, [0, 0, 1]), UP, atol=0.01)


# ---- sensor joint estimator --------------------------------------------------

RIGHT, FWD = np.array([1.0, 0, 0]), np.array([0, 1.0, 0])


def sensor_rotations(joints, side, heading_deg):
    """Sensor -> world rotations of the upper-arm and forearm IMUs."""
    frame = angles.body_frame(RIGHT, UP, side)
    pts = arm_points(joints, frame, side)
    c, s = np.cos(np.radians(heading_deg)), np.sin(np.radians(heading_deg))
    yaw = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    # Upper-arm IMU on the outer side of the arm, chip facing outward.
    lateral_now = np.cross(pts.d_upper, np.cross(frame.lateral, pts.d_upper))
    return (yaw @ sensor_rotation_xz(pts.d_upper, lateral_now + 1e-9 * frame.lateral),
            yaw @ sensor_rotation(pts.d_forearm, pts.palm_normal))


def body_rate_dps(r_prev, r_next, dt):
    """Gyro reading (sensor frame, deg/s) that turns r_prev into r_next in dt."""
    rel = r_prev.T @ r_next
    angle = np.arccos(np.clip((np.trace(rel) - 1) / 2, -1, 1))
    if angle < 1e-9:
        return [0.0, 0.0, 0.0]
    axis = np.array([rel[2, 1] - rel[1, 2], rel[0, 2] - rel[2, 0], rel[1, 0] - rel[0, 1]])
    axis /= 2 * np.sin(angle)
    return (np.degrees(axis * angle / dt)).tolist()


def packet_for(joints, side="right", t_ms=0, enc=(None, None), heading_deg=0.0, prev=None, dt=0.02):
    """Simulated ESP32 packet. heading_deg turns the whole body; prev gives the
    previous rotations so the gyro reports the motion in between."""
    upper, fore = sensor_rotations(joints, side, heading_deg)
    gyro_u = body_rate_dps(prev[0], upper, dt) if prev else [0.0] * 3
    gyro_f = body_rate_dps(prev[1], fore, dt) if prev else [0.0] * 3
    return {"t": t_ms, "imu": [imu_reading(upper, gyro_u), imu_reading(fore, gyro_f)],
            "enc": list(enc), "emg_mv": 80, "force_raw": None}


def calibrated_estimator(side="right", heading_deg=0.0, **kwargs):
    est = SensorJointEstimator(side=side, **kwargs)
    neutral = {"elbow_flex": 90.0}
    samples = []
    for i in range(50):
        est.ingest(packet_for(neutral, side, t_ms=i * 20, enc=(1000, 500), heading_deg=heading_deg))
        if i == 0 and est.filters["upper"].q is not None:
            # Real filters start with unrelated headings: turn the upper IMU's
            # world frame by 70 degrees about the vertical.
            c, s_ = np.cos(np.radians(35)), np.sin(np.radians(35))
            f = est.filters["upper"]
            f.q = q_multiply(np.array([c, 0, 0, s_]), f.q)
        samples.append(est.snapshot())
    est.calibrate(samples)
    return est


def settle(est, joints, side="right", heading_deg=0.0, enc=(None, None), steps=100):
    """Move smoothly from the neutral pose to `joints` over 2 s, then hold."""
    start = {"elbow_flex": 90.0}
    names = set(joints) | set(start)
    prev = sensor_rotations(start, side, heading_deg)
    t = 1000
    for i in range(1, steps + 26):
        k = min(i / steps, 1.0)
        pose = {n: (1 - k) * start.get(n, 0.0) + k * joints.get(n, 0.0) for n in names}
        t += 20
        est.ingest(packet_for(pose, side, t_ms=t, enc=enc, heading_deg=heading_deg, prev=prev))
        prev = sensor_rotations(pose, side, heading_deg)
    return est.joints()


@pytest.mark.parametrize("side", ["right", "left"])
@pytest.mark.parametrize("heading", [0.0, 37.0])
@pytest.mark.parametrize("pose", [
    {"elbow_flex": 90.0},
    {"elbow_flex": 30.0, "shoulder_flex": 40.0},
    {"elbow_flex": 120.0, "forearm_rot": 60.0},
    {"elbow_flex": 75.0, "forearm_rot": -50.0, "shoulder_abd": 25.0},
])
def test_sensor_pipeline_recovers_pose(side, heading, pose):
    est = calibrated_estimator(side, heading)
    joints, quality = settle(est, pose, side, heading)
    expected = {"shoulder_flex": 0.0, "shoulder_abd": 0.0, "forearm_rot": 0.0, **pose}
    for name, value in expected.items():
        assert joints[name] == pytest.approx(value, abs=1.0), (name, joints)
    assert quality["elbow_flex"] == 0.8  # IMU-derived, no encoder


def test_encoders_override_imu_elbow_and_give_wrist():
    est = calibrated_estimator(elbow_encoder=EncoderConfig(4000), wrist_encoder=EncoderConfig(2000, -1))
    joints, quality = settle(est, {"elbow_flex": 90.0}, enc=(1000 + 500, 500 + 100))
    assert joints["elbow_flex"] == pytest.approx(90 + 45)   # +500 of 4000 counts
    assert joints["wrist_flex"] == pytest.approx(-18)        # +100 of 2000, reversed
    assert quality["elbow_flex"] == 1.0


def test_forearm_imu_only():
    est = calibrated_estimator(upper_imu=None)
    joints, _ = settle(est, {"elbow_flex": 90.0, "forearm_rot": 45.0})
    assert "shoulder_flex" not in joints
    assert joints["forearm_rot"] == pytest.approx(45, abs=1.0)


def test_calibration_needs_bent_elbow():
    est = SensorJointEstimator()
    samples = []
    for i in range(30):
        est.ingest(packet_for({"elbow_flex": 0.0}, t_ms=i * 20))
        samples.append(est.snapshot())
    with pytest.raises(CalibrationFailed):
        est.calibrate(samples)


def test_no_angles_before_calibration():
    est = SensorJointEstimator()
    est.ingest(packet_for({"elbow_flex": 90.0}))
    assert est.joints() == ({}, {})


# ---- serial parsing ------------------------------------------------------------

def test_parse_packet_ignores_status_and_garbage():
    assert parse_packet("# BMI160 0x68 ready") is None
    assert parse_packet('{"t": 1, "imu": [nul') is None
    assert parse_packet('{"t": 5, "imu": [null, null]}')["t"] == 5


def test_fake_serial_produces_parsable_packets():
    port = FakeSerial(rate_hz=1000)
    packet = parse_packet(port.readline().decode())
    assert len(packet["imu"]) == 2 and json.dumps(packet)


# ---- hand IMU (wrist flexion and deviation) ---------------------------------

def hand_rotations(joints, side, hand_heading_deg):
    upper, fore = sensor_rotations(joints, side, 0.0)
    frame = angles.body_frame(RIGHT, UP, side)
    pts = arm_points(joints, frame, side)
    c, s = np.cos(np.radians(hand_heading_deg)), np.sin(np.radians(hand_heading_deg))
    yaw = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    return upper, fore, yaw @ sensor_rotation(pts.hand_dir, pts.palm_normal)


def hand_packet(rots, t_ms, prev=None):
    gyros = [body_rate_dps(p, r, 0.02) if prev else [0.0] * 3
             for p, r in zip(prev or rots, rots)]
    return {"t": t_ms, "imu": [imu_reading(r, g) for r, g in zip(rots, gyros)], "enc": [None, None]}


@pytest.mark.parametrize("side", ["right", "left"])
@pytest.mark.parametrize("wrist", [
    {"wrist_flex": 40.0}, {"wrist_flex": -50.0}, {"wrist_dev": 20.0, "wrist_flex": 10.0},
])
def test_hand_imu_gives_wrist_angles(side, wrist):
    """In the neutral pose wrist movement is a rotation about the vertical axis,
    which the accelerometer cannot see: the gyro has to carry it."""
    est = SensorJointEstimator(side=side, hand_imu=2)
    neutral = {"elbow_flex": 90.0}
    samples = []
    for i in range(50):
        est.ingest(hand_packet(hand_rotations(neutral, side, 50.0), i * 20))
        samples.append(est.snapshot())
    est.calibrate(samples)
    prev = hand_rotations(neutral, side, 50.0)
    steps = 100
    for i in range(1, steps + 26):
        k = min(i / steps, 1.0)
        pose = {**neutral, **{n: k * v for n, v in wrist.items()}}
        rots = hand_rotations(pose, side, 50.0)
        est.ingest(hand_packet(rots, 1000 + i * 20, prev))
        prev = rots
    joints, quality = est.joints()
    assert joints["wrist_flex"] == pytest.approx(wrist.get("wrist_flex", 0.0), abs=2.0)
    assert joints["wrist_dev"] == pytest.approx(wrist.get("wrist_dev", 0.0), abs=2.0)
    assert quality["wrist_flex"] > 0.5
