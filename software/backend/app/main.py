"""ModuRehab motion relay server.

Pose sources connect to /ws/publish, patient and therapist viewers connect to
/ws/view, and the web pages are served from software/web_dashboard/frontend.

Run (from software/backend):
    python -m app            # prints the addresses to open on other devices
    uvicorn app.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .hub import SOURCES, Hub, check_exercise, check_pose, now_ms
from .recordings import Recorder, list_recordings, load_poses, replay, resolve_recording

log = logging.getLogger("modurehab.server")

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_FRONTEND = BACKEND_DIR.parent / "web_dashboard" / "frontend"
DEFAULT_RECORDINGS = BACKEND_DIR / "recordings"


class ReplayRequest(BaseModel):
    name: str
    speed: float = Field(1.0, gt=0.05, le=10.0)
    loop: bool = False


def create_app(
    recordings_dir: Path | None = None,
    frontend_dir: Path | None = None,
    record: bool | None = None,
) -> FastAPI:
    recordings_dir = Path(recordings_dir or os.environ.get("MODUREHAB_RECORDINGS", DEFAULT_RECORDINGS))
    frontend_dir = Path(frontend_dir or DEFAULT_FRONTEND)
    if record is None:
        record = os.environ.get("MODUREHAB_RECORD", "1") != "0"

    app = FastAPI(title="ModuRehab motion relay")
    hub = Hub()
    app.state.hub = hub
    app.state.replay_task = None

    async def publish_pose(msg: dict) -> None:
        hub.latest_pose[msg["source"]] = msg
        await hub.broadcast(msg)

    # ---- pose sources ---------------------------------------------------

    @app.websocket("/ws/publish")
    async def publish(ws: WebSocket, source: str = "sensors"):
        if source not in SOURCES:
            await ws.close(code=1008)
            return
        await ws.accept()
        hub.publishers[ws] = source
        recorder = Recorder(recordings_dir, source) if record else None
        log.info("source connected: %s", source)
        hub.latest_status[source] = {"type": "status", "source": source,
                                     "state": "connected", "detail": "", "t_ms": now_ms()}
        await hub.broadcast(hub.latest_status[source])
        await hub.broadcast(hub.status())
        try:
            while True:
                text = await ws.receive_text()
                try:
                    msg = json.loads(text)
                except ValueError:
                    await ws.send_text(json.dumps({"type": "error", "error": "invalid JSON"}))
                    continue
                if not isinstance(msg, dict):
                    continue
                kind = msg.get("type")
                if kind == "pose":
                    error = check_pose(msg)
                    if error or msg["source"] != source:
                        await ws.send_text(json.dumps(
                            {"type": "error", "error": error or "source does not match connection"}))
                        continue
                    msg["rx_ms"] = now_ms()
                    if recorder:
                        recorder.write(msg)
                    await publish_pose(msg)
                elif kind == "status":
                    status = {"type": "status", "source": source,
                              "state": str(msg.get("state", ""))[:40],
                              "detail": str(msg.get("detail", ""))[:200], "t_ms": now_ms()}
                    hub.latest_status[source] = status
                    if recorder and recorder.path:
                        recorder.write(status)
                    await hub.broadcast(status)
        except WebSocketDisconnect:
            pass
        finally:
            hub.publishers.pop(ws, None)
            if recorder:
                recorder.close()
            if source not in hub.connected_sources():
                hub.latest_pose.pop(source, None)
                hub.latest_status[source] = {"type": "status", "source": source,
                                             "state": "disconnected", "detail": "", "t_ms": now_ms()}
                await hub.broadcast(hub.latest_status[source])
            log.info("source disconnected: %s", source)
            await hub.broadcast(hub.status())

    # ---- viewers ----------------------------------------------------------

    @app.websocket("/ws/view")
    async def view(ws: WebSocket):
        await ws.accept()
        hub.viewers.add(ws)
        await ws.send_text(json.dumps(hub.hello()))
        await hub.broadcast(hub.status())
        try:
            while True:
                try:
                    msg = json.loads(await ws.receive_text())
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                kind = msg.get("type")
                if kind == "calibrate":
                    target = msg.get("source") if msg.get("source") in SOURCES else None
                    sent = await hub.to_publishers({"type": "calibrate"}, target)
                    await ws.send_text(json.dumps({"type": "calibrate_sent", "sources": sent}))
                elif kind == "exercise":
                    exercise = check_exercise(msg)
                    if exercise is None:
                        await ws.send_text(json.dumps({"type": "error", "error": "invalid exercise"}))
                        continue
                    hub.exercise = exercise
                    await hub.broadcast(exercise)
                elif kind == "reset_reps":
                    await hub.broadcast({"type": "reset_reps", "t_ms": now_ms()})
        except WebSocketDisconnect:
            pass
        finally:
            hub.viewers.discard(ws)
            await hub.broadcast(hub.status())

    # ---- REST -------------------------------------------------------------

    @app.get("/api/status")
    async def status():
        task = app.state.replay_task
        return {**hub.status(), "recording": record,
                "replaying": bool(task and not task.done()), "exercise": hub.exercise}

    @app.get("/api/recordings")
    async def recordings():
        return list_recordings(recordings_dir)

    @app.get("/api/recordings/{name}")
    async def download(name: str):
        path = resolve_recording(recordings_dir, name)
        if path is None:
            raise HTTPException(404, "recording not found")
        return FileResponse(path, media_type="application/x-ndjson", filename=name)

    @app.post("/api/replay")
    async def start_replay(req: ReplayRequest):
        path = resolve_recording(recordings_dir, req.name)
        if path is None:
            raise HTTPException(404, "recording not found")
        poses = load_poses(path)
        if not poses:
            raise HTTPException(400, "recording has no poses")
        await stop_replay()

        async def run():
            try:
                await hub.broadcast({**hub.status(), "sources": sorted({*hub.connected_sources(), "replay"})})
                await replay(poses, publish_pose, req.speed, req.loop)
            finally:
                hub.latest_pose.pop("replay", None)
                await hub.broadcast({"type": "status", "source": "replay",
                                     "state": "disconnected", "detail": "", "t_ms": now_ms()})
                await hub.broadcast(hub.status())

        app.state.replay_task = asyncio.create_task(run())
        return {"replaying": req.name, "poses": len(poses)}

    @app.post("/api/replay/stop")
    async def stop_replay():
        task = app.state.replay_task
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        app.state.replay_task = None
        return {"replaying": None}

    if frontend_dir.is_dir():
        app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
    else:
        log.warning("frontend directory not found: %s", frontend_dir)

    return app


app = create_app()
