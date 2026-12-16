"""In-memory relay state: connected sources, viewers, latest poses, exercise."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field

from fastapi import WebSocket

log = logging.getLogger(__name__)

SOURCES = ("camera", "sensors", "demo", "replay")
JOINT_LIMITS = {
    "shoulder_flex": (-60.0, 180.0),
    "shoulder_abd": (-30.0, 180.0),
    "elbow_flex": (-10.0, 150.0),
    "forearm_rot": (-90.0, 90.0),
    "wrist_flex": (-80.0, 90.0),
    "wrist_dev": (-25.0, 40.0),
}
SEND_TIMEOUT_S = 1.0


def now_ms() -> int:
    return int(time.time() * 1000)


def check_pose(msg: dict) -> str | None:
    """Return an error message if a pose message breaks the v1 contract."""
    if msg.get("v") != 1:
        return "unsupported protocol version"
    if msg.get("source") not in SOURCES:
        return "unknown source"
    if msg.get("side") not in ("right", "left"):
        return "side must be right or left"
    if not isinstance(msg.get("session"), str) or not msg["session"]:
        return "missing session"
    if not isinstance(msg.get("t_ms"), int):
        return "t_ms must be an integer"
    joints = msg.get("joints")
    if not isinstance(joints, dict):
        return "joints must be an object"
    for name, value in joints.items():
        if name not in JOINT_LIMITS:
            return f"unknown joint {name}"
        low, high = JOINT_LIMITS[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            return f"{name} out of range"
    return None


def check_exercise(msg: dict) -> dict | None:
    """Return a cleaned exercise definition, or None if invalid."""
    joint = msg.get("joint")
    if joint not in JOINT_LIMITS:
        return None
    try:
        low, high = float(msg["low"]), float(msg["high"])
        target = int(msg.get("target_reps", 10))
    except (KeyError, TypeError, ValueError):
        return None
    if not low < high or not 1 <= target <= 500:
        return None
    return {"type": "exercise", "joint": joint, "low": low, "high": high,
            "target_reps": target, "name": str(msg.get("name", ""))[:60]}


@dataclass
class Hub:
    viewers: set[WebSocket] = field(default_factory=set)
    publishers: dict[WebSocket, str] = field(default_factory=dict)
    latest_pose: dict[str, dict] = field(default_factory=dict)
    latest_status: dict[str, dict] = field(default_factory=dict)
    exercise: dict | None = None

    def connected_sources(self) -> list[str]:
        return sorted(set(self.publishers.values()))

    def status(self) -> dict:
        return {
            "type": "server_status",
            "sources": self.connected_sources(),
            "viewers": len(self.viewers),
            "t_ms": now_ms(),
        }

    def hello(self) -> dict:
        return {
            "type": "hello",
            "sources": self.connected_sources(),
            "exercise": self.exercise,
            "poses": list(self.latest_pose.values()),
            "statuses": list(self.latest_status.values()),
        }

    async def _send(self, ws: WebSocket, text: str) -> bool:
        try:
            await asyncio.wait_for(ws.send_text(text), SEND_TIMEOUT_S)
            return True
        except Exception:
            return False

    async def broadcast(self, message: dict | str) -> None:
        text = message if isinstance(message, str) else json.dumps(message, separators=(",", ":"))
        viewers = list(self.viewers)
        results = await asyncio.gather(*(self._send(v, text) for v in viewers))
        for viewer, ok in zip(viewers, results):
            if not ok:
                self.viewers.discard(viewer)

    async def to_publishers(self, message: dict, source: str | None = None) -> int:
        text = json.dumps(message)
        sent = 0
        for ws, src in list(self.publishers.items()):
            if source in (None, src) and await self._send(ws, text):
                sent += 1
        return sent
