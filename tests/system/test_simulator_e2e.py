"""End-to-end: real server + real pose sources + a viewer, over real sockets.

Run from the repository root:
    .venv/Scripts/python -m pytest tests/system
"""

import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "software" / "backend"))
sys.path.insert(0, str(ROOT / "software" / "data_processing"))

uvicorn = pytest.importorskip("uvicorn")
from websockets.sync.client import connect  # noqa: E402

from app.main import create_app  # noqa: E402
from modurehab_motion.protocol import make_pose_message  # noqa: E402
from modurehab_motion.publisher import Publisher  # noqa: E402
from modurehab_motion.sources.demo import demo_joints  # noqa: E402
from modurehab_motion.sources.sensors import main as sensors_main  # noqa: E402


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(tmp_path):
    port = free_port()
    app = create_app(recordings_dir=tmp_path / "rec")
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    srv = uvicorn.Server(config)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not srv.started:
        if time.time() > deadline:
            raise RuntimeError("server did not start")
        time.sleep(0.05)
    yield f"127.0.0.1:{port}", tmp_path / "rec"
    srv.should_exit = True
    thread.join(timeout=5)


def collect(address, seconds, kinds=("pose", "status")):
    out = []
    with connect(f"ws://{address}/ws/view") as ws:
        end = time.time() + seconds
        while time.time() < end:
            try:
                msg = json.loads(ws.recv(timeout=0.5))
            except TimeoutError:
                continue
            if msg["type"] in kinds:
                out.append(msg)
    return out


def test_demo_source_reaches_viewer_and_is_recorded(server):
    address, rec_dir = server
    pub = Publisher(f"ws://{address}", "demo")

    def run():
        start = time.monotonic()
        while time.monotonic() - start < 2.5:
            t = time.monotonic() - start
            pub.send(make_pose_message("demo", "e2e", "right", demo_joints("curl", t)))
            time.sleep(1 / 30)
        pub.close()

    sender = threading.Thread(target=run)
    sender.start()
    msgs = collect(address, 2.0, kinds=("pose",))
    sender.join()

    assert len(msgs) > 30, "expected roughly 30 poses per second"
    elbows = [m["joints"]["elbow_flex"] for m in msgs]
    assert max(elbows) - min(elbows) > 20, "the arm should be moving"
    latency = [m["rx_ms"] - m["t_ms"] for m in msgs]
    assert sorted(latency)[len(latency) // 2] < 50, "median source->server delay under 50 ms"
    files = list(rec_dir.glob("*_demo_e2e.jsonl"))
    assert files and len(files[0].read_text().splitlines()) >= len(msgs)


def test_simulated_sensor_hardware_calibrates_and_streams(server):
    address, _ = server
    argv = ["--port", "fake", "--server", f"ws://{address}", "--session", "e2e"]
    thread = threading.Thread(target=lambda: _run_for(sensors_main, argv, 11.0), daemon=True)
    thread.start()
    msgs = collect(address, 11.0)
    states = [m["state"] for m in msgs if m["type"] == "status" and m["source"] == "sensors"]
    poses = [m for m in msgs if m["type"] == "pose" and m["source"] == "sensors"]
    assert "calibrating" in states and "calibrated" in states
    assert poses, "sensor poses should stream after calibration"
    # The fake ESP32 holds the neutral pose (elbow 90) for 6 s, then curls 40-140.
    elbows = [p["joints"]["elbow_flex"] for p in poses]
    assert 35 < min(elbows) and max(elbows) < 145
    assert "emg_mv" in poses[-1]["signals"]


def _run_for(fn, argv, seconds):
    """Run the sensor source's main() and stop it after `seconds`.

    The source stops on KeyboardInterrupt (Ctrl+C), so the fake serial port
    raises one when the time is up.
    """
    import modurehab_motion.sources.sensors as mod

    original = mod.FakeSerial.readline
    stop_at = time.monotonic() + seconds

    def limited(self):
        if time.monotonic() > stop_at:
            raise KeyboardInterrupt
        return original(self)

    mod.FakeSerial.readline = limited
    try:
        fn(argv)
    finally:
        mod.FakeSerial.readline = original
