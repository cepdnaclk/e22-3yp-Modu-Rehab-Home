"""Protocol, smoothing, calibration and the recording comparison tool."""

import json

import numpy as np
import pytest

from modurehab_motion.calibration import CalibrationError, CalibrationSession, JointOffsets
from modurehab_motion.compare import compare, load
from modurehab_motion.filters import OneEuroFilter
from modurehab_motion.protocol import clamp_joints, make_pose_message, validate_pose_message
from modurehab_motion.sources.demo import demo_joints


# ---- protocol --------------------------------------------------------------

def test_make_pose_message_is_valid_and_clamped():
    msg = make_pose_message("sensors", "s1", "right",
                            {"elbow_flex": 200.0, "wrist_flex": 10.0}, {"elbow_flex": 1.4})
    assert msg["joints"]["elbow_flex"] == 150.0
    assert msg["quality"]["elbow_flex"] == 1.0
    validate_pose_message(msg)


@pytest.mark.parametrize("change", [
    {"type": "other"}, {"v": 2}, {"source": "radar"}, {"side": "middle"},
    {"session": ""}, {"t_ms": "now"}, {"joints": {"knee": 3}}, {"joints": {"elbow_flex": 999}},
])
def test_validate_rejects_bad_messages(change):
    msg = make_pose_message("demo", "s1", "left", {"elbow_flex": 30.0})
    msg.update(change)
    with pytest.raises(ValueError):
        validate_pose_message(msg)


def test_clamp_drops_nan_and_unknown():
    assert clamp_joints({"elbow_flex": float("nan"), "knee": 1, "wrist_dev": -90}) == {"wrist_dev": -25.0}


def test_demo_exercises_stay_in_range():
    for exercise in ("curl", "wrist", "rotation", "reach", "all"):
        for t in np.linspace(0, 8, 50):
            make_pose_message("demo", "s", "right", demo_joints(exercise, t))


# ---- smoothing -------------------------------------------------------------

def test_one_euro_reduces_jitter_when_still():
    rng = np.random.default_rng(0)
    f = OneEuroFilter(min_cutoff=1.0, beta=0.02)
    raw = 45 + rng.normal(0, 2.0, 300)
    out = np.array([f(v, i / 30) for i, v in enumerate(raw)])
    assert out[100:].std() < raw[100:].std() / 2


def test_one_euro_follows_fast_motion():
    f = OneEuroFilter(min_cutoff=1.0, beta=0.05)
    values = [f(0.0 if i < 30 else 90.0, i / 30) for i in range(60)]
    assert values[-1] == pytest.approx(90, abs=2)  # caught up within 1 s


def test_one_euro_ignores_repeated_timestamp():
    f = OneEuroFilter()
    f(10.0, 1.0)
    assert f(50.0, 1.0) == 10.0


# ---- calibration -------------------------------------------------------------

def test_calibration_session_timeline():
    cal = CalibrationSession(countdown_s=3, hold_s=2)
    cal.start(0.0)
    assert cal.update(1.0, {"a": 1}) == "countdown" and cal.samples == []
    assert cal.update(3.5, {"a": 1}) == "collecting"
    assert cal.update(4.5, {"a": 2}) == "collecting"
    assert cal.update(5.5, {"a": 3}) == "done"
    assert [s["a"] for s in cal.samples] == [1, 2]


def test_offsets_make_neutral_pose_read_neutral():
    samples = [{"elbow_flex": 84.0 + (i % 3), "wrist_flex": 6.0} for i in range(30)]
    offsets = JointOffsets.from_samples(samples)
    corrected = offsets.apply({"elbow_flex": 85.0, "wrist_flex": 6.0})
    assert corrected["elbow_flex"] == pytest.approx(90.0)
    assert corrected["wrist_flex"] == pytest.approx(0.0)


def test_calibration_rejects_movement_and_too_few_samples():
    moving = [{"elbow_flex": float(v)} for v in range(0, 120, 4)]
    with pytest.raises(CalibrationError):
        JointOffsets.from_samples(moving)
    with pytest.raises(CalibrationError):
        JointOffsets.from_samples([{"elbow_flex": 90.0}] * 3)


# ---- comparison tool ---------------------------------------------------------

def test_compare_pairs_nearest_samples(tmp_path):
    path = tmp_path / "session.jsonl"
    lines = []
    for i in range(50):
        t = 1_000_000 + i * 33
        lines.append(make_pose_message("sensors", "s", "right", {"elbow_flex": 60.0}, t_ms=t))
        lines.append(make_pose_message("replay", "s", "right", {"elbow_flex": 63.0}, t_ms=t + 10))
    path.write_text("\n".join(json.dumps(m) for m in lines), encoding="utf-8")
    report = compare(load(path, "sensors"), load(path, "replay"))
    assert report["elbow_flex"]["pairs"] == 50
    assert report["elbow_flex"]["bias"] == pytest.approx(3.0)
    assert report["elbow_flex"]["mae"] == pytest.approx(3.0)
