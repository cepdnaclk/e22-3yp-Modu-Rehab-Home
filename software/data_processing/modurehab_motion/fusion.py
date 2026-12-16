"""IMU sensor fusion: accelerometer + gyroscope -> orientation quaternion.

The gyroscope gives smooth rotation but drifts over time; the accelerometer
senses gravity, which never drifts but is noisy and disturbed by motion.
The Madgwick filter blends the two. Without a magnetometer (the BMI160 has
none) heading (yaw) is not corrected and slowly drifts, while tilt stays
stable.

Quaternions are numpy arrays [w, x, y, z] that rotate sensor-frame vectors
into the world frame, whose +z axis points up (against gravity).
"""

from __future__ import annotations

import numpy as np


def q_normalize(q: np.ndarray) -> np.ndarray:
    return q / np.linalg.norm(q)


def q_multiply(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    w1, x1, y1, z1 = a
    w2, x2, y2, z2 = b
    return np.array([
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    ])


def q_conjugate(q: np.ndarray) -> np.ndarray:
    return np.array([q[0], -q[1], -q[2], -q[3]])


def q_to_matrix(q: np.ndarray) -> np.ndarray:
    w, x, y, z = q_normalize(q)
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
    ])


def q_rotate(q: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Rotate a sensor-frame vector into the world frame."""
    return q_to_matrix(q) @ np.asarray(v, dtype=float)


def q_from_vectors(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """Shortest rotation taking direction src onto direction dst."""
    a = np.asarray(src, float) / np.linalg.norm(src)
    b = np.asarray(dst, float) / np.linalg.norm(dst)
    d = float(np.dot(a, b))
    if d < -0.999999:
        axis = np.cross([1.0, 0.0, 0.0], a)
        if np.linalg.norm(axis) < 1e-6:
            axis = np.cross([0.0, 1.0, 0.0], a)
        axis /= np.linalg.norm(axis)
        return np.array([0.0, *axis])
    c = np.cross(a, b)
    return q_normalize(np.array([1.0 + d, *c]))


def q_from_matrix(m: np.ndarray) -> np.ndarray:
    t = np.trace(m)
    if t > 0:
        s = 2.0 * np.sqrt(t + 1.0)
        q = [0.25 * s, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = 2.0 * np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2])
        q = [(m[2, 1] - m[1, 2]) / s, 0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s]
    elif m[1, 1] > m[2, 2]:
        s = 2.0 * np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2])
        q = [(m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s]
    else:
        s = 2.0 * np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1])
        q = [(m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s]
    return q_normalize(np.array(q))


class MadgwickIMU:
    """Madgwick gradient-descent orientation filter (accelerometer + gyro)."""

    def __init__(self, beta: float = 0.1):
        self.beta = beta
        self.q: np.ndarray | None = None

    def reset(self) -> None:
        self.q = None

    def update(self, accel_g: np.ndarray, gyro_dps: np.ndarray, dt_s: float) -> np.ndarray:
        a = np.asarray(accel_g, dtype=float)
        g = np.radians(np.asarray(gyro_dps, dtype=float))
        a_norm = np.linalg.norm(a)

        if self.q is None:
            # Start from the tilt the accelerometer reports (heading = 0).
            self.q = q_from_vectors(a, [0.0, 0.0, 1.0]) if a_norm > 1e-6 else np.array([1.0, 0, 0, 0])
            return self.q

        q = self.q
        q_dot = 0.5 * q_multiply(q, np.array([0.0, *g]))

        if a_norm > 1e-6:
            ax, ay, az = a / a_norm
            w, x, y, z = q
            # Error between measured and expected gravity in the sensor frame.
            f = np.array([
                2 * (x * z - w * y) - ax,
                2 * (w * x + y * z) - ay,
                2 * (0.5 - x * x - y * y) - az,
            ])
            jac = np.array([
                [-2 * y, 2 * z, -2 * w, 2 * x],
                [2 * x, 2 * w, 2 * z, 2 * y],
                [0.0, -4 * x, -4 * y, 0.0],
            ])
            step = jac.T @ f
            norm = np.linalg.norm(step)
            if norm > 1e-12:
                q_dot = q_dot - self.beta * step / norm

        self.q = q_normalize(q + q_dot * dt_s)
        return self.q
