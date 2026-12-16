"""Relay server: publish -> view, validation, control messages, recordings."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def pose(source="sensors", elbow=45.0, t_ms=None, session="test"):
    return {"type": "pose", "v": 1, "source": source, "session": session, "side": "right",
            "t_ms": t_ms or int(time.time() * 1000), "joints": {"elbow_flex": elbow}}


@pytest.fixture
def client(tmp_path):
    app = create_app(recordings_dir=tmp_path / "rec", frontend_dir=tmp_path / "missing")
    with TestClient(app) as c:
        c.rec_dir = tmp_path / "rec"
        yield c


def receive_until(ws, kind, limit=20):
    for _ in range(limit):
        msg = ws.receive_json()
        if msg["type"] == kind:
            return msg
    raise AssertionError(f"no {kind} message")


def test_pose_reaches_every_viewer(client):
    with client.websocket_connect("/ws/view") as v1, client.websocket_connect("/ws/view") as v2:
        assert v1.receive_json()["type"] == "hello"
        assert v2.receive_json()["type"] == "hello"
        with client.websocket_connect("/ws/publish?source=sensors") as pub:
            pub.send_text(json.dumps(pose(elbow=72.5)))
            for v in (v1, v2):
                msg = receive_until(v, "pose")
                assert msg["joints"]["elbow_flex"] == 72.5
                assert "rx_ms" in msg


def test_invalid_pose_is_rejected_not_relayed(client):
    with client.websocket_connect("/ws/view") as viewer:
        viewer.receive_json()
        with client.websocket_connect("/ws/publish?source=sensors") as pub:
            pub.send_text(json.dumps(pose(elbow=500)))
            assert pub.receive_json()["type"] == "error"
            pub.send_text(json.dumps(pose(source="demo")))  # wrong source for this socket
            assert pub.receive_json()["type"] == "error"
            pub.send_text("not json")
            assert pub.receive_json()["type"] == "error"
            pub.send_text(json.dumps(pose(elbow=10)))
            assert receive_until(viewer, "pose")["joints"]["elbow_flex"] == 10


def test_new_viewer_gets_latest_pose_and_sources(client):
    with client.websocket_connect("/ws/publish?source=demo") as pub:
        pub.send_text(json.dumps(pose(source="demo", elbow=33)))
        time.sleep(0.1)
        with client.websocket_connect("/ws/view") as viewer:
            hello = viewer.receive_json()
            assert hello["sources"] == ["demo"]
            assert hello["poses"][0]["joints"]["elbow_flex"] == 33


def test_calibrate_is_forwarded_to_sources(client):
    with client.websocket_connect("/ws/publish?source=sensors") as pub:
        with client.websocket_connect("/ws/view") as viewer:
            viewer.receive_json()
            viewer.send_text(json.dumps({"type": "calibrate"}))
            assert pub.receive_json() == {"type": "calibrate"}
            assert receive_until(viewer, "calibrate_sent")["sources"] == 1


def test_status_messages_are_relayed(client):
    with client.websocket_connect("/ws/view") as viewer:
        viewer.receive_json()
        with client.websocket_connect("/ws/publish?source=sensors") as pub:
            pub.send_text(json.dumps({"type": "status", "state": "calibrating", "detail": "Hold still"}))
            assert receive_until(viewer, "status")["state"] == "connected"
            msg = receive_until(viewer, "status")
            assert msg["source"] == "sensors" and msg["state"] == "calibrating"


def test_exercise_is_shared_and_validated(client):
    with client.websocket_connect("/ws/view") as therapist, client.websocket_connect("/ws/view") as patient:
        therapist.receive_json()
        patient.receive_json()
        therapist.send_text(json.dumps({"type": "exercise", "joint": "elbow_flex",
                                        "low": 30, "high": 90, "target_reps": 12}))
        ex = receive_until(patient, "exercise")
        assert ex["target_reps"] == 12 and ex["joint"] == "elbow_flex"
        therapist.send_text(json.dumps({"type": "exercise", "joint": "knee", "low": 1, "high": 2}))
        assert receive_until(therapist, "error")["error"] == "invalid exercise"
    assert client.get("/api/status").json()["exercise"]["high"] == 90


def test_unknown_source_is_refused(client):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/publish?source=radar") as ws:
            ws.receive_json()


def test_recording_list_download_and_replay(client):
    with client.websocket_connect("/ws/publish?source=sensors") as pub:
        base = int(time.time() * 1000)
        for i in range(5):
            pub.send_text(json.dumps(pose(elbow=10.0 * i, t_ms=base + 20 * i, session="trial 1")))
        time.sleep(0.2)
    items = client.get("/api/recordings").json()
    assert len(items) == 1 and "_sensors_trial-1.jsonl" in items[0]["name"]
    name = items[0]["name"]
    lines = client.get(f"/api/recordings/{name}").text.strip().splitlines()
    assert len(lines) == 5

    assert client.get("/api/recordings/..%2Fsecret.jsonl").status_code == 404
    assert client.post("/api/replay", json={"name": "nope.jsonl"}).status_code == 404

    with client.websocket_connect("/ws/view") as viewer:
        viewer.receive_json()
        assert client.post("/api/replay", json={"name": name, "speed": 4}).json()["poses"] == 5
        seen = []
        while len(seen) < 5:
            msg = viewer.receive_json()
            if msg["type"] == "pose":
                assert msg["source"] == "replay"
                seen.append(msg["joints"]["elbow_flex"])
        assert seen == [0.0, 10.0, 20.0, 30.0, 40.0]
    # Replays are not re-recorded.
    assert len(client.get("/api/recordings").json()) == 1


def test_disconnected_source_is_not_offered_to_new_viewers(client):
    with client.websocket_connect("/ws/publish?source=sensors") as pub:
        pub.send_text(json.dumps(pose(source="sensors", elbow=20)))
        time.sleep(0.1)
    time.sleep(0.1)
    with client.websocket_connect("/ws/view") as viewer:
        hello = viewer.receive_json()
        assert hello["poses"] == [] and hello["sources"] == []
        states = {s["source"]: s["state"] for s in hello["statuses"]}
        assert states["sensors"] == "disconnected"
