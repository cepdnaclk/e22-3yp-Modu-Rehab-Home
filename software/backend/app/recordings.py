"""Session recording (.jsonl, one message per line) and server-side replay."""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Awaitable, Callable, TextIO

SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]+\.jsonl$")


def safe_label(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", text).strip("-")[:40] or "session"


class Recorder:
    """Writes every message from one publisher connection to its own file."""

    def __init__(self, directory: Path, source: str):
        self.directory = directory
        self.source = source
        self.path: Path | None = None
        self._fh: TextIO | None = None

    def write(self, message: dict) -> None:
        if self._fh is None:
            self.directory.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            session = safe_label(str(message.get("session", "session")))
            self.path = self.directory / f"{stamp}_{self.source}_{session}.jsonl"
            self._fh = self.path.open("a", encoding="utf-8")
        self._fh.write(json.dumps(message, separators=(",", ":")) + "\n")
        self._fh.flush()

    def close(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None


def list_recordings(directory: Path) -> list[dict]:
    if not directory.exists():
        return []
    items = []
    for path in sorted(directory.glob("*.jsonl"), reverse=True):
        stat = path.stat()
        items.append({"name": path.name, "bytes": stat.st_size,
                      "modified_ms": int(stat.st_mtime * 1000)})
    return items


def resolve_recording(directory: Path, name: str) -> Path | None:
    if not SAFE_NAME.match(name):
        return None
    path = (directory / name).resolve()
    if path.parent != directory.resolve() or not path.is_file():
        return None
    return path


def load_poses(path: Path) -> list[dict]:
    poses = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("type") == "pose":
                poses.append(msg)
    return poses


async def replay(
    poses: list[dict], emit: Callable[[dict], Awaitable[None]],
    speed: float = 1.0, loop: bool = False,
) -> None:
    """Re-send recorded poses with their original timing, as source 'replay'."""
    if not poses:
        return
    while True:
        t0_rec, t0 = poses[0]["t_ms"], time.monotonic()
        for msg in poses:
            due = t0 + (msg["t_ms"] - t0_rec) / 1000.0 / speed
            delay = due - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            out = dict(msg, source="replay", t_ms=int(time.time() * 1000))
            out["rx_ms"] = out["t_ms"]
            await emit(out)
        if not loop:
            return
