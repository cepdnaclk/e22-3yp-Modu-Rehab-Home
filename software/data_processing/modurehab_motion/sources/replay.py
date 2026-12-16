"""Replay a recorded .jsonl session to the server at its original speed.

Run:  python -m modurehab_motion.sources.replay ../backend/recordings/<file>.jsonl
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from ..protocol import now_ms
from ..publisher import Publisher
from .common import base_parser, setup_logging


def load_poses(path: Path) -> list[dict]:
    poses = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("type") == "pose":
                poses.append(msg)
    return poses


def main(argv: list[str] | None = None) -> None:
    parser = base_parser(__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--loop", action="store_true")
    args = parser.parse_args(argv)
    setup_logging(args.verbose)

    poses = load_poses(args.recording)
    if not poses:
        raise SystemExit(f"no pose messages in {args.recording}")
    pub = Publisher(args.server, "replay")
    print(f"Replaying {len(poses)} poses from {args.recording.name} - Ctrl+C to stop")
    try:
        while True:
            t0_rec, t0 = poses[0]["t_ms"], time.monotonic()
            for msg in poses:
                due = t0 + (msg["t_ms"] - t0_rec) / 1000.0 / args.speed
                time.sleep(max(0.0, due - time.monotonic()))
                out = dict(msg, source="replay", t_ms=now_ms())
                out.pop("rx_ms", None)
                pub.send(out)
            if not args.loop:
                break
    except KeyboardInterrupt:
        pass
    finally:
        pub.close()


if __name__ == "__main__":
    main()
