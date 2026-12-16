"""Camera pose source: webcam -> MediaPipe -> joint angles -> server.

Run:  python -m modurehab_motion.sources.camera --side right --preview

Keys in the preview window:  c = calibrate,  q / Esc = quit.
"""

from __future__ import annotations

import logging
import time
import urllib.request
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

from ..calibration import CalibrationError, CalibrationSession, JointOffsets
from ..camera_model import POSE, compute_camera_joints, pick_hand
from ..filters import JointSmoother
from ..protocol import make_pose_message
from ..publisher import Publisher
from .common import base_parser, setup_logging, status_message

log = logging.getLogger("camera")

MODEL_DIR = Path(__file__).resolve().parents[2] / "models"
MODELS = {
    "pose_landmarker_full.task": "https://storage.googleapis.com/mediapipe-models/"
    "pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task",
    "hand_landmarker.task": "https://storage.googleapis.com/mediapipe-models/"
    "hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task",
}
MIN_QUALITY = 0.3  # below this a joint keeps its last good value


def ensure_model(name: str) -> Path:
    path = MODEL_DIR / name
    if not path.exists():
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {name} (first run only)...")
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(MODELS[name], tmp)
        tmp.replace(path)
    return path


def create_landmarkers():
    running = vision.RunningMode.VIDEO
    pose = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(ensure_model("pose_landmarker_full.task"))),
        running_mode=running, num_poses=1,
        min_pose_detection_confidence=0.5, min_tracking_confidence=0.5))
    hands = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(ensure_model("hand_landmarker.task"))),
        running_mode=running, num_hands=2,
        min_hand_detection_confidence=0.5, min_tracking_confidence=0.5))
    return pose, hands


class CameraTracker:
    """Turns MediaPipe results into smoothed, calibrated joint angles."""

    def __init__(self, side: str):
        self.side = side
        self.smoother = JointSmoother(min_cutoff=1.2, beta=0.03)
        self.offsets = JointOffsets()
        self.calibration = CalibrationSession()
        self.last: dict[str, float] = {}
        self.debug: dict = {}

    def process(self, pose_result, hand_result, t_s: float):
        """Return (joints, quality, raw_joints) or None when nobody is visible."""
        if not pose_result.pose_world_landmarks:
            self.debug = {}
            return None
        world = pose_result.pose_world_landmarks[0]
        image = pose_result.pose_landmarks[0]
        pose = np.array([[p.x, p.y, p.z] for p in world])
        vis = np.array([p.visibility if p.visibility is not None else 0.0 for p in image])

        wrist_i = POSE[f"{self.side}_wrist"]
        hand_world, hand_img = None, None
        if hand_result.hand_landmarks:
            wrists = [(h[0].x, h[0].y) for h in hand_result.hand_landmarks]
            labels = [c[0].category_name if c else None for c in (hand_result.handedness or [])]
            match = pick_hand((image[wrist_i].x, image[wrist_i].y), wrists,
                              hand_labels=labels or None, side=self.side)
            if match is not None:
                hand_world = np.array([[p.x, p.y, p.z] for p in hand_result.hand_world_landmarks[match]])
                hand_img = hand_result.hand_landmarks[match]

        raw, quality = compute_camera_joints(pose, vis, hand_world, self.side)
        self.debug = {"image": image, "hand": hand_img}

        good = {k: v for k, v in self.offsets.apply(raw).items() if quality.get(k, 0) >= MIN_QUALITY}
        self.last.update(self.smoother.update(good, t_s))
        return dict(self.last), quality, raw


def draw_preview(frame, tracker: CameraTracker, joints, quality, status: str, fps: float):
    """Mirror the image for the person watching, and overlay the tracked arm."""
    h, w = frame.shape[:2]
    view = cv2.flip(frame, 1)

    def px(lm):
        return int((1.0 - lm.x) * w), int(lm.y * h)

    image = tracker.debug.get("image")
    if image is not None:
        side = tracker.side
        chain = [POSE[f"{side}_shoulder"], POSE[f"{side}_elbow"], POSE[f"{side}_wrist"]]
        for a, b in zip(chain, chain[1:]):
            cv2.line(view, px(image[a]), px(image[b]), (255, 170, 40), 4)
        for i in chain:
            cv2.circle(view, px(image[i]), 7, (255, 255, 255), -1)
    hand = tracker.debug.get("hand")
    if hand is not None:
        for i in (0, 5, 9, 13, 17):
            cv2.circle(view, px(hand[i]), 5, (80, 220, 120), -1)

    y = 28
    for name in ("elbow_flex", "wrist_flex", "wrist_dev", "forearm_rot", "shoulder_flex", "shoulder_abd"):
        if name in joints:
            q = quality.get(name, 0.0)
            colour = (90, 230, 90) if q >= 0.6 else (60, 200, 230) if q >= MIN_QUALITY else (120, 120, 120)
            cv2.putText(view, f"{name:14s} {joints[name]:7.1f} deg  q={q:.2f}", (12, y),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, colour, 2, cv2.LINE_AA)
            y += 26
    cv2.putText(view, f"{fps:4.1f} fps", (w - 120, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    if status:
        cv2.rectangle(view, (0, h - 50), (w, h), (40, 40, 40), -1)
        cv2.putText(view, status, (12, h - 17), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    return view


def main(argv: list[str] | None = None) -> None:
    parser = base_parser(__doc__)
    parser.add_argument("--camera", type=int, default=0, help="camera index (default: %(default)s)")
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--height", type=int, default=540)
    parser.add_argument("--preview", action="store_true", help="show the camera window")
    parser.add_argument("--no-calibrate", action="store_true",
                        help="skip the automatic calibration at start-up")
    args = parser.parse_args(argv)
    setup_logging(args.verbose)

    cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW) if hasattr(cv2, "CAP_DSHOW") else cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        raise SystemExit(f"cannot open camera {args.camera}; try --camera 1")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)

    pose_lm, hand_lm = create_landmarkers()
    pub = Publisher(args.server, "camera")
    tracker = CameraTracker(args.side)

    start = time.monotonic()
    last_ts_ms = -1
    fps, last_frame_t = 0.0, start
    last_state = ""
    banner = ""
    banner_until = 0.0
    if not args.no_calibrate:
        tracker.calibration.start(0.0)

    print(f"Tracking the {args.side} arm - send to {args.server}. "
          "Press c to calibrate, q to quit (preview window).")
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                log.warning("camera frame not received")
                time.sleep(0.05)
                continue
            t = time.monotonic() - start
            ts_ms = max(int(t * 1000), last_ts_ms + 1)  # MediaPipe needs increasing times
            last_ts_ms = ts_ms
            now = time.monotonic()
            fps = 0.9 * fps + 0.1 / max(now - last_frame_t, 1e-3)
            last_frame_t = now

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)  # NOT mirrored: geometry must stay real
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = tracker.process(pose_lm.detect_for_video(image, ts_ms),
                                     hand_lm.detect_for_video(image, ts_ms), t)

            for cmd in pub.poll_commands():
                if cmd.get("type") == "calibrate":
                    tracker.calibration.start(t)

            # Calibration state machine.
            cal = tracker.calibration
            raw = result[2] if result else None
            state = cal.update(t, raw)
            status_text = cal.status_text(t)
            if state == "done":
                cal.finish()
                try:
                    # Camera angles jitter more than sensors, so allow 10 deg spread.
                    tracker.offsets = JointOffsets.from_samples(cal.samples, max_std_deg=10.0)
                    tracker.smoother.reset()
                    tracker.last.clear()
                    banner, state = "Calibrated", "calibrated"
                    log.info("calibration offsets: %s", tracker.offsets.to_dict())
                    pub.send(status_message("camera", "calibrated", str(tracker.offsets.to_dict())))
                except CalibrationError as exc:
                    banner, state = f"Calibration failed: {exc}", "calibration_failed"
                    log.warning("%s", banner)
                    pub.send(status_message("camera", "calibration_failed", str(exc)))
                banner_until = t + 3.0
            elif state in ("countdown", "collecting"):
                if status_text != last_state:
                    pub.send(status_message("camera", "calibrating", status_text))
                    last_state = status_text
            else:
                tracking = "tracking" if result else "no_person"
                if tracking != last_state:
                    pub.send(status_message("camera", tracking,
                                            "" if result else "Step into view of the camera"))
                    last_state = tracking

            joints, quality = ({}, {}) if result is None else (result[0], result[1])
            if joints:
                pub.send(make_pose_message("camera", args.session, args.side, joints, quality))

            if args.preview:
                text = status_text or (banner if t < banner_until else "")
                if not result:
                    text = text or "No person detected - step into view"
                cv2.imshow("ModuRehab camera source", draw_preview(frame, tracker, joints, quality, text, fps))
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break
                if key == ord("c"):
                    tracker.calibration.start(t)
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        pose_lm.close()
        hand_lm.close()
        pub.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
