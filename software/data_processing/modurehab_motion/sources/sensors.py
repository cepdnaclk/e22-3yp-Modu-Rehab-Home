"""Sensor pose source: ESP32 (motion-stream firmware) over USB serial -> server.

Run:  python -m modurehab_motion.sources.sensors --port COM11 --side right

Wear the sensors as described in docs/design/motion-protocol.md. Calibration
starts automatically: hold the neutral pose (upper arm at your side, elbow at
90 degrees, forearm forward, thumb up) when the countdown ends.
Use --port fake to test the whole pipeline without hardware.
"""

from __future__ import annotations

import json
import logging
import math
import time

import numpy as np

from ..calibration import CalibrationSession
from ..filters import JointSmoother
from ..protocol import make_pose_message
from ..publisher import Publisher
from ..sensor_model import CalibrationFailed, EncoderConfig, SensorJointEstimator
from .common import base_parser, setup_logging, status_message

log = logging.getLogger("sensors")


def parse_packet(line: str) -> dict | None:
    """Return a packet dict, or None for status lines and corrupted data."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    try:
        packet = json.loads(line)
    except ValueError:
        return None
    return packet if isinstance(packet, dict) and "t" in packet else None


class FakeSerial:
    """Simulated ESP32: two IMUs doing slow elbow curls, for testing at a desk."""

    def __init__(self, rate_hz: float = 50.0):
        from ..angles import body_frame

        self._frame = body_frame(np.array([1.0, 0, 0]), np.array([0, 0, 1.0]), "right")
        self.period = 1.0 / rate_hz
        self.start = time.monotonic()
        self.next_t = self.start

    def _imu(self, x_axis: np.ndarray, y_hint: np.ndarray) -> list[float]:
        # Sensor axes in world: X along the segment, Z completes the frame.
        x = x_axis / np.linalg.norm(x_axis)
        y = y_hint - np.dot(y_hint, x) * x
        y /= np.linalg.norm(y)
        r = np.column_stack([x, y, np.cross(x, y)])  # sensor -> world
        accel = r.T @ np.array([0.0, 0.0, 1.0])  # at rest, accelerometer reads +1 g "up"
        return [*np.round(accel, 4).tolist(), 0.0, 0.0, 0.0]

    def readline(self) -> bytes:
        from ..kinematics import arm_points

        delay = self.next_t - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.next_t += self.period
        t = time.monotonic() - self.start
        # First 6 s: neutral pose for calibration, then curls.
        flex = 90.0 if t < 6 else 90 + 50 * math.sin(2 * math.pi * (t - 6) / 4)
        pts = arm_points({"elbow_flex": flex}, self._frame, "right")
        packet = {
            "t": int(t * 1000),
            "imu": [self._imu(pts.d_upper, self._frame.forward),
                    self._imu(pts.d_forearm, pts.palm_normal)],
            "enc": [None, None],
            "emg_mv": round(70 + 300 * max(0.0, math.sin(2 * math.pi * t / 4)), 1),
            "force_raw": None,
        }
        return (json.dumps(packet) + "\n").encode()

    def close(self) -> None:
        pass


def open_port(port: str, baud: int):
    if port == "fake":
        return FakeSerial()
    import serial  # pyserial

    return serial.Serial(port, baud, timeout=1)


def main(argv: list[str] | None = None) -> None:
    parser = base_parser(__doc__)
    parser.add_argument("--port", required=True, help="serial port, e.g. COM11, or 'fake'")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--upper-imu", type=int, default=0,
                        help="IMU slot on the upper arm (0 = 0x68, 1 = 0x69, -1 = none)")
    parser.add_argument("--forearm-imu", type=int, default=1,
                        help="IMU slot on the forearm (0 = 0x68, 1 = 0x69, -1 = none)")
    parser.add_argument("--hand-imu", type=int, default=-1,
                        help="IMU slot on the back of the hand (2 = third IMU, -1 = none)")
    parser.add_argument("--elbow-cpr", type=float, default=0,
                        help="elbow encoder counts per revolution (0 = not fitted)")
    parser.add_argument("--wrist-cpr", type=float, default=0,
                        help="wrist encoder counts per revolution (0 = not fitted)")
    parser.add_argument("--elbow-dir", type=float, choices=(1, -1), default=1)
    parser.add_argument("--wrist-dir", type=float, choices=(1, -1), default=1)
    parser.add_argument("--rate", type=float, default=30.0, help="messages per second to the server")
    args = parser.parse_args(argv)
    setup_logging(args.verbose)

    estimator = SensorJointEstimator(
        side=args.side,
        upper_imu=None if args.upper_imu < 0 else args.upper_imu,
        forearm_imu=None if args.forearm_imu < 0 else args.forearm_imu,
        hand_imu=None if args.hand_imu < 0 else args.hand_imu,
        elbow_encoder=EncoderConfig(args.elbow_cpr, args.elbow_dir) if args.elbow_cpr > 0 else None,
        wrist_encoder=EncoderConfig(args.wrist_cpr, args.wrist_dir) if args.wrist_cpr > 0 else None,
    )
    smoother = JointSmoother(min_cutoff=2.0, beta=0.05)
    calibration = CalibrationSession(countdown_s=5.0, hold_s=2.0)
    port = open_port(args.port, args.baud)
    pub = Publisher(args.server, "sensors")

    start = time.monotonic()
    calibration.start(0.0)
    last_send = 0.0
    last_status = ""
    last_packet_t = time.monotonic()
    print(f"Reading {args.port}; hold the neutral pose when the countdown ends. Ctrl+C to stop.")
    try:
        while True:
            line = port.readline().decode("utf-8", errors="replace")
            t = time.monotonic() - start
            if line.startswith("#"):
                log.info("ESP32: %s", line.strip("# \r\n"))
            packet = parse_packet(line)
            if packet is None:
                if time.monotonic() - last_packet_t > 2.0 and last_status != "no_data":
                    pub.send(status_message("sensors", "no_data", "No data from the ESP32"))
                    last_status = "no_data"
                continue
            last_packet_t = time.monotonic()
            estimator.ingest(packet)

            for cmd in pub.poll_commands():
                if cmd.get("type") == "calibrate":
                    calibration.start(t)

            state = calibration.update(t, estimator.snapshot())
            if state in ("countdown", "collecting"):
                text = calibration.status_text(t)
                if text != last_status:
                    pub.send(status_message("sensors", "calibrating", text))
                    print(text)
                    last_status = text
            elif state == "done":
                calibration.finish()
                try:
                    estimator.calibrate(calibration.samples)
                    smoother.reset()
                    pub.send(status_message("sensors", "calibrated"))
                    print("Calibrated - streaming joint angles")
                    last_status = "calibrated"
                except CalibrationFailed as exc:
                    pub.send(status_message("sensors", "calibration_failed", str(exc)))
                    print(f"Calibration failed: {exc}. Retrying.")
                    calibration.start(t)
                    last_status = ""

            if t - last_send < 1.0 / args.rate:
                continue
            last_send = t
            joints, quality = estimator.joints()
            if not joints:
                continue
            joints = smoother.update(joints, t)
            signals = {"emg_mv": packet.get("emg_mv"), "force_raw": packet.get("force_raw")}
            pub.send(make_pose_message("sensors", args.session, args.side, joints, quality, signals))
    except KeyboardInterrupt:
        pass
    finally:
        port.close()
        pub.close()


if __name__ == "__main__":
    main()
