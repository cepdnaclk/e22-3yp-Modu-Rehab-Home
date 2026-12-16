"""Compare two recordings of the same movement (e.g. live sensors vs a replay).

Both sources must have run at the same time on computers with synchronised
clocks (normally the same computer). Each sample of the test recording is
paired with the nearest reference sample within --max-gap milliseconds.

Run:
    python -m modurehab_motion.compare REFERENCE.jsonl TEST.jsonl
    python -m modurehab_motion.compare session.jsonl --ref-source sensors --test-source replay
"""

from __future__ import annotations

import argparse
import bisect
import json
from pathlib import Path

import numpy as np

from .protocol import JOINTS


def load(path: Path, source: str | None = None) -> list[dict]:
    poses = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("type") == "pose" and (source is None or msg.get("source") == source):
                poses.append(msg)
    poses.sort(key=lambda m: m["t_ms"])
    return poses


def compare(reference: list[dict], test: list[dict], max_gap_ms: int = 50) -> dict[str, dict]:
    ref_t = [m["t_ms"] for m in reference]
    diffs: dict[str, list[float]] = {j: [] for j in JOINTS}
    for msg in test:
        i = bisect.bisect_left(ref_t, msg["t_ms"])
        candidates = [k for k in (i - 1, i) if 0 <= k < len(ref_t)]
        if not candidates:
            continue
        k = min(candidates, key=lambda c: abs(ref_t[c] - msg["t_ms"]))
        if abs(ref_t[k] - msg["t_ms"]) > max_gap_ms:
            continue
        for joint in JOINTS:
            a, b = reference[k]["joints"].get(joint), msg["joints"].get(joint)
            if a is not None and b is not None:
                diffs[joint].append(b - a)
    report = {}
    for joint, d in diffs.items():
        if d:
            arr = np.array(d)
            report[joint] = {
                "pairs": len(arr),
                "bias": float(arr.mean()),
                "mae": float(np.abs(arr).mean()),
                "rmse": float(np.sqrt((arr ** 2).mean())),
                "max_abs": float(np.abs(arr).max()),
            }
    return report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reference", type=Path)
    parser.add_argument("test", type=Path, nargs="?")
    parser.add_argument("--ref-source")
    parser.add_argument("--test-source")
    parser.add_argument("--max-gap", type=int, default=50, help="pairing window in ms")
    args = parser.parse_args(argv)

    reference = load(args.reference, args.ref_source)
    test = load(args.test or args.reference, args.test_source)
    report = compare(reference, test, args.max_gap)
    if not report:
        raise SystemExit("no overlapping samples - were both sources running at the same time?")
    print(f"{'joint':15s} {'pairs':>6s} {'bias':>7s} {'MAE':>7s} {'RMSE':>7s} {'max':>7s}   (degrees)")
    for joint, r in report.items():
        print(f"{joint:15s} {r['pairs']:6d} {r['bias']:7.1f} {r['mae']:7.1f} {r['rmse']:7.1f} {r['max_abs']:7.1f}")


if __name__ == "__main__":
    main()
