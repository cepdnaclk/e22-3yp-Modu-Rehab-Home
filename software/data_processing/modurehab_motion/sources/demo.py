"""Synthetic exercise motion: test the server and viewers without a person.

Run:  python -m modurehab_motion.sources.demo --exercise curl
"""

from __future__ import annotations

import math
import time

from ..protocol import make_pose_message
from ..publisher import Publisher
from .common import base_parser, setup_logging

EXERCISES = ("curl", "wrist", "rotation", "reach", "all")


def demo_joints(exercise: str, t: float) -> dict[str, float]:
    """Joint angles for a smooth repeating exercise, one repetition per 4 s."""
    phase = 0.5 - 0.5 * math.cos(2 * math.pi * t / 4.0)  # 0 -> 1 -> 0
    joints = {"shoulder_flex": 5.0, "shoulder_abd": 5.0, "elbow_flex": 90.0,
              "forearm_rot": 0.0, "wrist_flex": 0.0, "wrist_dev": 0.0}
    if exercise in ("curl", "all"):
        joints["elbow_flex"] = 15 + 115 * phase
        joints["forearm_rot"] = 70.0  # palm up during curls
    if exercise in ("wrist", "all"):
        joints["wrist_flex"] = 60 * math.sin(2 * math.pi * t / 4.0)
        joints["wrist_dev"] = 15 * math.sin(2 * math.pi * t / 8.0)
    if exercise in ("rotation", "all"):
        joints["forearm_rot"] = 75 * math.sin(2 * math.pi * t / 4.0)
    if exercise in ("reach", "all"):
        joints["shoulder_flex"] = 10 + 80 * phase
        joints["elbow_flex"] = 100 - 85 * phase
    return joints


def main(argv: list[str] | None = None) -> None:
    parser = base_parser(__doc__)
    parser.add_argument("--exercise", choices=EXERCISES, default="curl")
    parser.add_argument("--rate", type=float, default=30.0, help="messages per second")
    parser.add_argument("--duration", type=float, default=0.0,
                        help="stop after this many seconds (0 = run until Ctrl+C)")
    args = parser.parse_args(argv)
    setup_logging(args.verbose)

    pub = Publisher(args.server, "demo")
    start = time.monotonic()
    period = 1.0 / args.rate
    print(f"Streaming '{args.exercise}' demo to {args.server} - press Ctrl+C to stop")
    try:
        while True:
            t = time.monotonic() - start
            if args.duration and t > args.duration:
                break
            joints = demo_joints(args.exercise, t)
            pub.send(make_pose_message("demo", args.session, args.side, joints,
                                       quality={k: 1.0 for k in joints}))
            time.sleep(max(0.0, period - ((time.monotonic() - start) - t)))
    except KeyboardInterrupt:
        pass
    finally:
        pub.close()


if __name__ == "__main__":
    main()
