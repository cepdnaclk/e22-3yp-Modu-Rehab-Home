---
layout: page
title: Motion simulator protocol
permalink: /design/motion-protocol.html
---

# Motion simulator protocol (v1)

This document is the contract between every **pose source** (sensors,
replay, demo), the **relay server** (`software/backend/app/`) and every
**viewer** (`software/web_dashboard/frontend/`). Any source that produces this
message can drive the 3D arm, so a source can be swapped without touching the
server or the viewers.

```
pose source ──/ws/publish──► server ──/ws/view──► patient viewer
(sensors,                     (relay,             therapist viewer
 sensors later)                record, replay)
```

## Joint angles

All angles are in **degrees**, for the tracked arm (`side`), measured from the
**neutral calibration pose**:

> Upper arm relaxed and vertical at the side, elbow bent to 90°, forearm pointing
> straight forward and horizontal, thumb pointing up, wrist straight.

| Key | Zero | Positive direction | Accepted range |
| --- | --- | --- | --- |
| `shoulder_flex` | Upper arm hanging down | Arm raised forward (flexion) | −60 … 180 |
| `shoulder_abd` | Upper arm hanging down | Arm raised sideways, away from the body (abduction) | −30 … 180 |
| `elbow_flex` | Elbow fully straight | Elbow bending (flexion) | −10 … 150 |
| `forearm_rot` | Thumb up / palm facing the body | Palm turning up (supination); negative is pronation | −90 … 90 |
| `wrist_flex` | Hand in line with the forearm | Hand bending toward the palm (flexion); negative is extension | −80 … 90 |
| `wrist_dev` | Hand in line with the forearm | Hand tilting toward the little finger (ulnar); negative is radial | −25 … 40 |

Values outside the accepted range are clamped by the sources, and the viewer
never bends the model beyond these limits.

The model does not represent humeral (upper-arm) rotation. When the elbow
bends, the viewer always moves the forearm forward in the plane of the
shoulder movement.

## Pose message (source → server → viewers)

```json
{
  "type": "pose",
  "v": 1,
  "source": "sensors",
  "session": "demo-001",
  "side": "right",
  "t_ms": 1765550000123,
  "joints":  { "shoulder_flex": 4.1, "shoulder_abd": 2.0, "elbow_flex": 72.3,
               "forearm_rot": 0.0, "wrist_flex": 15.2, "wrist_dev": -3.1 },
  "quality": { "shoulder_flex": 0.97, "shoulder_abd": 0.97, "elbow_flex": 0.95,
               "forearm_rot": 0.30, "wrist_flex": 0.80, "wrist_dev": 0.80 },
  "signals": { "emg_mv": 212, "force_raw": -568101 }
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `type` | yes | Always `"pose"`. |
| `v` | yes | Protocol version, currently `1`. |
| `source` | yes | `sensors`, `demo` or `replay`. Viewers show one arm per source. |
| `session` | yes | Free-text session identifier used for recordings. Never a patient's name. |
| `side` | yes | `right` or `left`. |
| `t_ms` | yes | Sample time in Unix milliseconds on the source computer. |
| `joints` | yes | Any subset of the six joint keys above. Missing joints keep their last value. |
| `quality` | no | 0–1 confidence per joint. Below 0.4 the viewer greys the segment out. |
| `signals` | no | Extra raw measurements, such as `emg_mv` or `force_raw`, for therapist charts. |

The server adds `rx_ms`, its own receive time, before relaying the message.

## Control messages

| Message | Direction | Effect |
| --- | --- | --- |
| `{"type":"status","source":"sensors","state":"calibrating","detail":"Hold still 2 s"}` | source → viewers | Shows calibration or tracking state on screen. |
| `{"type":"calibrate"}` | viewer → server → sources | Starts the calibration countdown on every connected source. |
| `{"type":"exercise","joint":"elbow_flex","low":30,"high":90,"target_reps":10}` | viewer → all viewers | Sets the exercise for the repetition counter. The server keeps the latest one. |
| `{"type":"reset_reps"}` | viewer → all viewers | Resets every repetition counter. |
| `{"type":"hello", ...}` | server → viewer | Sent on connection with the connected sources, current exercise and last poses. |
| `{"type":"server_status", ...}` | server → viewers | Sent when a source connects or disconnects. |

## Sensor serial packet (ESP32 → sensor source)

The ESP32 `motion-stream` firmware prints one JSON object per line at 50 Hz on
USB serial. Lines starting with `#` are human-readable status messages.

```json
{"t":123456,"imu":[[0.01,-0.99,0.02,0.10,-0.05,0.02],null,null,null],"enc":[null,null],"emg_mv":212,"force_raw":-568101}
```

| Field | Meaning |
| --- | --- |
| `t` | ESP32 `millis()` time stamp. |
| `imu` | Four entries: `[0]` upper arm (bus 0, `0x68`), `[1]` forearm (bus 0, `0x69`), `[2]` hand (bus 1, `0x68`), `[3]` trunk/spare (bus 1, `0x69`). Each is `[ax, ay, az]` in g and `[gx, gy, gz]` in °/s after gyro bias removal, or `null` when absent. |
| `enc` | Raw counts for the elbow and wrist quadrature encoders, or `null` when the pins are unassigned. |
| `emg_mv` | GPIO1 voltage in mV after the 10 kΩ/10 kΩ divider. |
| `force_raw` | Latest HX711 raw count, or `null`. |

Each IMU is strapped with its **X axis pointing along the limb segment toward
the hand**. The calibration pose corrects small strap misalignments.
