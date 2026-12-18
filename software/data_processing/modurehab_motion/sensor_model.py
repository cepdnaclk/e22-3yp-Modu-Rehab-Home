"""ESP32 sensor packets -> joint angles.

Sensor layout (see docs/design/motion-protocol.md):
    IMU 0 (BMI160 0x68) on the OUTER side of the upper arm:
        X axis pointing down the arm toward the elbow,
        chip side (Z axis) facing away from the body.
    IMU 1 (BMI160 0x69) on the forearm: X axis pointing toward the hand
        (any rotation around the forearm is fine).
    IMU 2 (optional, second I2C bus, 0x68) on the back of the hand: X axis
        pointing toward the fingers, chip facing away from the palm. It gives
        wrist flexion and deviation relative to the forearm IMU.
    Encoder 0 on the elbow, encoder 1 on the wrist (optional).

Each IMU's orientation comes from its own Madgwick filter. Each filter starts
with its own arbitrary heading (yaw), so the two IMUs do NOT share a world
frame. Calibration in the neutral pose (upper arm vertical, elbow 90 degrees,
forearm forward, thumb up) therefore works out, separately for each IMU:
    * where the body's forward/right/up directions are in that IMU's world
      (forearm IMU: from where the forearm points; upper-arm IMU: from where
      its chip faces, which is the body's outward direction),
    * the segment's axis in the sensor's own frame (correcting strap tilt),
    * the palm normal in the forearm sensor's frame,
    * the encoder zero counts.
Every vector is then expressed in one body frame (x = right, y = forward,
z = up) and the same angle functions in angles.py produce the joints.

Without a magnetometer each IMU's heading slowly drifts on its own, which
slowly corrupts the angles that depend on heading. Recalibrate every few
minutes, and prefer encoders for elbow and wrist flexion.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import angles
from .fusion import MadgwickIMU, q_to_matrix
from .protocol import NEUTRAL_POSE

WORLD_UP = np.array([0.0, 0.0, 1.0])
BODY_RIGHT = np.array([1.0, 0.0, 0.0])


@dataclass
class EncoderConfig:
    counts_per_rev: float
    direction: float = 1.0  # set to -1 if the angle moves the wrong way


@dataclass
class SegmentCalibration:
    world_to_body: np.ndarray  # 3x3: this IMU's world frame -> body frame
    axis: np.ndarray  # segment direction in the sensor frame
    palm_normal: np.ndarray | None = None  # forearm only, sensor frame


@dataclass
class SensorCalibration:
    frame: angles.BodyFrame  # body frame in body coordinates
    upper: SegmentCalibration | None
    forearm: SegmentCalibration | None
    encoder_zero: list[float | None] = field(default_factory=lambda: [None, None])
    hand: SegmentCalibration | None = None


class CalibrationFailed(RuntimeError):
    pass


def _mean_unit(vectors: list[np.ndarray]) -> np.ndarray:
    return angles.normalize(np.mean(vectors, axis=0))


def _horizontal(v: np.ndarray, what: str) -> np.ndarray:
    flat = angles.reject(np.asarray(v, float), WORLD_UP)
    if np.linalg.norm(flat) < 0.5:
        raise CalibrationFailed(what)
    return angles.normalize(flat)


def _world_to_body(forward: np.ndarray) -> np.ndarray:
    """Rows are the body's right, forward and up axes in an IMU's world."""
    right = np.cross(forward, WORLD_UP)
    return np.vstack([right, forward, WORLD_UP])


class SensorJointEstimator:
    def __init__(
        self,
        side: str = "right",
        upper_imu: int | None = 0,
        forearm_imu: int | None = 1,
        hand_imu: int | None = None,
        elbow_encoder: EncoderConfig | None = None,
        wrist_encoder: EncoderConfig | None = None,
        beta: float = 0.1,
    ):
        self.side = side
        self.imu_index = {"upper": upper_imu, "forearm": forearm_imu, "hand": hand_imu}
        self.encoders = [elbow_encoder, wrist_encoder]
        self.filters = {name: MadgwickIMU(beta) for name in self.imu_index}
        self.orientation: dict[str, np.ndarray | None] = {name: None for name in self.imu_index}
        self.encoder_counts: list[float | None] = [None, None]
        self.calibration: SensorCalibration | None = None
        self._last_t_ms: int | None = None

    # ---- streaming -------------------------------------------------------

    def ingest(self, packet: dict) -> None:
        """Update the orientation filters and encoder state from one packet."""
        t = int(packet.get("t", 0))
        dt = 0.02 if self._last_t_ms is None else (t - self._last_t_ms) / 1000.0
        if not 0.0 < dt < 0.2:
            dt = 0.02
        self._last_t_ms = t

        imus = packet.get("imu") or []
        for segment, idx in self.imu_index.items():
            reading = imus[idx] if idx is not None and idx < len(imus) else None
            if reading is None or len(reading) != 6:
                self.orientation[segment] = None
                self.filters[segment].reset()
                continue
            accel, gyro = np.array(reading[:3]), np.array(reading[3:])
            self.orientation[segment] = self.filters[segment].update(accel, gyro, dt)

        enc = packet.get("enc") or []
        for i in range(2):
            self.encoder_counts[i] = enc[i] if i < len(enc) else None

    def snapshot(self) -> dict:
        """State captured for each calibration sample."""
        return {
            **{name: None if q is None else q.copy() for name, q in self.orientation.items()},
            "enc": list(self.encoder_counts),
        }

    # ---- calibration -----------------------------------------------------

    def calibrate(self, samples: list[dict]) -> SensorCalibration:
        if len(samples) < 10:
            raise CalibrationFailed("not enough sensor samples; is the ESP32 streaming?")
        fore_q = [s["forearm"] for s in samples if s["forearm"] is not None]
        upper_q = [s["upper"] for s in samples if s["upper"] is not None]
        hand_q = [s["hand"] for s in samples if s.get("hand") is not None]
        if not fore_q and not upper_q:
            raise CalibrationFailed("no IMU data received")

        frame = angles.body_frame(BODY_RIGHT, WORLD_UP, self.side)
        lateral_sign = 1.0 if self.side == "right" else -1.0
        upper = forearm = hand = None

        def pointing_segment(quats: list[np.ndarray], what: str) -> SegmentCalibration:
            # Forearm and hand are both horizontal and pointing forward in the
            # neutral pose, so they share this calibration.
            pointing = _mean_unit([q_to_matrix(q) @ [1.0, 0, 0] for q in quats])
            fwd = _horizontal(pointing, what)
            m = _world_to_body(fwd)
            medial = -lateral_sign * m[0]  # body's medial direction in this IMU's world
            return SegmentCalibration(
                world_to_body=m,
                axis=_mean_unit([q_to_matrix(q).T @ fwd for q in quats]),
                palm_normal=_mean_unit([q_to_matrix(q).T @ medial for q in quats]),
            )

        if fore_q:
            forearm = pointing_segment(
                fore_q, "forearm is not horizontal; bend the elbow to 90 degrees")
        if hand_q:
            hand = pointing_segment(
                hand_q, "hand is not horizontal; hold the neutral pose with a straight wrist")

        if upper_q:
            facing = _mean_unit([q_to_matrix(q) @ [0, 0, 1.0] for q in upper_q])
            lateral = _horizontal(
                facing, "upper-arm IMU chip must face away from the body (see mounting notes)")
            right = lateral_sign * lateral
            fwd = np.cross(WORLD_UP, right)
            upper = SegmentCalibration(
                world_to_body=_world_to_body(fwd),
                axis=_mean_unit([q_to_matrix(q).T @ (-WORLD_UP) for q in upper_q]),
            )

        zero: list[float | None] = []
        for i in range(2):
            counts = [s["enc"][i] for s in samples if s["enc"][i] is not None]
            zero.append(float(np.mean(counts)) if counts else None)

        self.calibration = SensorCalibration(frame, upper, forearm, zero, hand)
        return self.calibration

    # ---- angles ----------------------------------------------------------

    def _encoder_angle(self, i: int, neutral: float) -> float | None:
        cfg, counts = self.encoders[i], self.encoder_counts[i]
        zero = self.calibration.encoder_zero[i] if self.calibration else None
        if cfg is None or counts is None or zero is None:
            return None
        return neutral + cfg.direction * (counts - zero) * 360.0 / cfg.counts_per_rev

    def joints(self) -> tuple[dict[str, float], dict[str, float]]:
        cal = self.calibration
        if cal is None:
            return {}, {}
        joints: dict[str, float] = {}
        quality: dict[str, float] = {}
        q_u, q_f = self.orientation["upper"], self.orientation["forearm"]

        def to_body(q, seg: SegmentCalibration | None, v_sensor):
            if q is None or seg is None or v_sensor is None:
                return None
            return seg.world_to_body @ q_to_matrix(q) @ v_sensor

        d_u = to_body(q_u, cal.upper, cal.upper.axis if cal.upper else None)
        d_f = to_body(q_f, cal.forearm, cal.forearm.axis if cal.forearm else None)
        n = to_body(q_f, cal.forearm, cal.forearm.palm_normal if cal.forearm else None)

        if d_u is not None:
            joints["shoulder_flex"], joints["shoulder_abd"] = angles.shoulder_angles(d_u, cal.frame)
            quality["shoulder_flex"] = quality["shoulder_abd"] = 0.9

        elbow = self._encoder_angle(0, NEUTRAL_POSE["elbow_flex"])
        if elbow is not None:
            joints["elbow_flex"], quality["elbow_flex"] = elbow, 1.0
        elif d_u is not None and d_f is not None:
            joints["elbow_flex"] = angles.elbow_flexion(d_u, d_f)
            quality["elbow_flex"] = 0.8

        if d_f is not None and n is not None:
            upper = d_u if d_u is not None else -cal.frame.up  # assume arm at side
            rot = angles.forearm_rotation(upper, d_f, n, cal.frame, self.side)
            if rot is not None:
                joints["forearm_rot"] = rot
                quality["forearm_rot"] = 0.85 if d_u is not None else 0.6

        wrist = self._encoder_angle(1, NEUTRAL_POSE["wrist_flex"])
        q_h = self.orientation["hand"]
        if wrist is not None:
            joints["wrist_flex"], quality["wrist_flex"] = wrist, 1.0
        if q_h is not None and cal.hand is not None and d_f is not None:
            h = to_body(q_h, cal.hand, cal.hand.axis)
            n_h = to_body(q_h, cal.hand, cal.hand.palm_normal)
            a = angles.side_sign(self.side) * np.cross(h, n_h)
            if np.linalg.norm(a) > 0.2:
                flex, dev = angles.wrist_angles(d_f, h, angles.normalize(a), n_h)
                if wrist is None:
                    joints["wrist_flex"], quality["wrist_flex"] = flex, 0.75
                joints["wrist_dev"], quality["wrist_dev"] = dev, 0.6  # heading drift affects this most
        return joints, quality
