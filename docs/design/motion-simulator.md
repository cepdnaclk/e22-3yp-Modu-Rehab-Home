---
layout: page
title: Motion simulator
permalink: /design/motion-simulator.html
---

# Motion simulator

The motion simulator shows a live 3D arm (shoulder, elbow, forearm and wrist)
that copies the person doing an exercise. The patient and the therapist each
open a web page and watch the same movement at the same time.

It is driven by the wearable sensors: BMI160 IMUs (and optional joint
encoders) on an ESP32-S3. The [protocol](motion-protocol.md) defines the
joint-angle message, so the demo and replay sources can drive the same pages
without hardware.

> Development prototype — not a medical device. IMU angles drift without a
> magnetometer, and nothing here has been clinically validated.

## How it fits together

```
  ESP32 ───► sensor source ──┐  joint angles (JSON over WebSocket)
                             ├──────────────► relay server ──► patient page
  demo / replay sources ─────┘                 records every  ──► therapist page
                                               session (.jsonl)
```

| Part | Folder | What it does |
| --- | --- | --- |
| Motion maths and sources | `software/data_processing/modurehab_motion/` | Turns IMU/encoder readings into joint angles, smooths and calibrates them, and sends them to the server. |
| Relay server | `software/backend/app/` | Receives angles from sources, forwards them to every open page, records sessions, replays recordings and relays calibration and exercise commands. |
| Web pages | `software/web_dashboard/frontend/` | 3D arm (Three.js), patient view, and therapist view with charts, exercise setup and replay. |
| Firmware | `firmware/esp32/src/main.cpp` | Streams both BMI160s, the encoders, EMG and the HX711 as JSON lines at 50 Hz. |
| Tests | `software/*/tests/`, `tests/system/` | Angle maths, sensor fusion, server and full-system tests. |

Only joint angles travel over the network.

## One-time setup (Windows)

From the repository root, in a terminal:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r software\backend\requirements.txt -r software\data_processing\requirements.txt
```

**Why a virtual environment (`.venv`):** it keeps this project's packages
separate from other Python projects on the computer. The folder is ignored by Git.

## Running it

Use separate terminals. Leave each program running.

**1. Start the server** (from `software/backend`):

```powershell
..\..\.venv\Scripts\python -m app
```

It prints the addresses to open, for example `http://localhost:8000/` on this
computer and `http://192.168.1.23:8000/` for other devices on the same Wi-Fi.
If another device cannot connect, allow Python through Windows Firewall for
private networks.

**2. Open the pages:**
- `http://localhost:8000/patient.html`: the patient view.
- `http://<address>:8000/therapist.html`: the therapist view, on the same computer or another device on the same network.

**3. Start one movement source** (from `software/data_processing`):

```powershell
# No hardware needed: a synthetic exercise
..\..\.venv\Scripts\python -m modurehab_motion.sources.demo --exercise curl

# Wearable sensors on the ESP32 (after flashing the motion-stream firmware)
..\..\.venv\Scripts\python -m modurehab_motion.sources.sensors --port COM11 --side right

# Simulated ESP32, to rehearse the sensor workflow without hardware
..\..\.venv\Scripts\python -m modurehab_motion.sources.sensors --port fake
```

Add `--session trial-01` to label the recording. Use a code, **never a
patient's name**. Add `--server ws://<address>:8000` when the source runs on a
different computer from the server.

Several sources can run at once. The therapist view shows the extra ones as
see-through "ghost" arms, which is how a replay and live sensor angles are compared
later.

## Calibration (every session)

All sources measure angles relative to the **neutral pose**:

> Upper arm relaxed and vertical at the side, elbow bent to 90°, forearm
> pointing forward, thumb up, wrist straight.

Calibration starts automatically when the sensor source starts. It can
be repeated with **Calibrate** on either page. The source counts down, then the person holds still for 2 s.

**Why:** every body shape and sensor strap is slightly
different. Holding a known pose turns those offsets into numbers that can be
subtracted. If the person moves during the hold, calibration fails and asks
them to retry.

## Using the pages

**Patient view.** It shows the 3D arm, seen from behind by default so the arm
moves on the same side as the patient's own arm. Below it are the repetition
counter, a gauge for the exercise angle with the target band, and short
coaching hints.

**Therapist view:**
- the 3D arm with viewpoint presets;
- each source's status and delay;
- live angles with a data-quality bar for each joint;
- charts of the angles over the last 20 s, plus EMG when sensors are running;
- exercise setup, using a preset or a custom joint, range and repetitions, sent to the patient page;
- the repetition count and the range reached;
- the recordings list, with replay and download.

**Repetitions** use two thresholds. A repetition counts when the joint rises
above **Target above** and then returns below **Start below**. Two thresholds
stop small wobbles near a single line from counting as extra repetitions.

**Grey segments** mean the source is unsure about that joint (quality below
0.4), for example when a sensor stops sending data. The arm keeps the last good
angle instead of jumping.

## Sensor mode (after wiring)

1. Wire the sensors as listed in [`board_config.h`](../../firmware/esp32/include/board_config.h):
   - **Upper-arm BMI160:** I2C address `0x68` (SA0 → GND).
   - **Forearm BMI160:** address `0x69` (SA0 → 3V3).
   - **I2C bus 0:** both arm IMUs share SDA GPIO8 and SCL GPIO9.
   - **Hand BMI160 (optional):** second I2C bus, SDA GPIO10 and SCL GPIO11 (proposed pins), address `0x68`. A spare/trunk BMI160 can use `0x69` on the same bus.
   - **HX711:** DT on GPIO4, SCK on GPIO5.
   - **EMG:** GPIO1 through the 10 kΩ/10 kΩ divider.
   - **Encoders:** set their pins in `board_config.h` once the encoder type is known.
2. Flash the default PlatformIO environment `esp32-s3-n16r8`. Keep the sensors
   still for 2 s after reset: the LED is blue during gyro calibration and green while streaming.
3. Check the stream in the Serial Monitor. Expect one `{"t":…}` line every
   20 ms. Then close the monitor: only one program can use the COM port.
4. Strap the sensors on:
   - **Upper-arm IMU:** on the outer side of the upper arm, X axis pointing
     down toward the elbow, chip facing away from the body.
   - **Forearm IMU:** on the forearm, X axis pointing toward the hand.
   - **Hand IMU (optional):** on the back of the hand, X axis toward the fingers, chip facing away from the palm. Run the source with `--hand-imu 2`.
5. Run the sensor source and hold the neutral pose when the countdown ends.

With encoders fitted, pass their counts per revolution, for example
`--elbow-cpr 2400 --wrist-cpr 2400`. Add `--elbow-dir -1` if an angle moves the
wrong way. Encoders give the elbow and wrist flexion directly and are preferred
over the IMU estimate.

**What each sensor measures:**

| Joint | Source in sensor mode |
| --- | --- |
| Shoulder flexion/abduction | Upper-arm IMU |
| Elbow flexion | Elbow encoder; otherwise the angle between the two IMUs |
| Forearm rotation | Forearm IMU, relative to the upper arm |
| Wrist flexion | Wrist encoder; otherwise the hand IMU relative to the forearm IMU |
| Wrist deviation | Hand IMU relative to the forearm IMU (needs `--hand-imu 2`) |

**Drift:** the BMI160 has no magnetometer, so each IMU's heading slowly
wanders. Tilt stays correct. Recalibrate every few minutes during long
sessions, or send `b` to the firmware to repeat the gyro bias calibration while
the sensors are still.

## Testing

Run every automated test from the repository root:

```powershell
.venv\Scripts\python -m pytest software\data_processing
.venv\Scripts\python -m pytest software\backend
.venv\Scripts\python -m pytest tests\system
```

| Test | What it proves |
| --- | --- |
| `test_angles.py` | Hand-checked angle signs (flexion, abduction, supination, ulnar deviation) for both arms. A round trip turns 648 known poses into 3D arm geometry and back into the same angles. |
| `test_sensors.py` | Madgwick fusion works. Simulated IMUs moving smoothly into known poses, with different start headings, are recovered within 1°. Encoders and missing-sensor cases are handled. |
| `test_processing.py` | Message validation, smoothing, calibration, and the comparison tool. |
| `test_server.py` | Relaying to several viewers, rejecting bad data, calibration and exercise commands, recordings, and replay. |
| `tests/system` | A real server, sources and a viewer over real sockets: rate, delay, recording, and the full sensor calibration flow. |

The measurement checks with a person and a goniometer are in
[`tests/sensors/simulator-validation.md`](../../tests/sensors/simulator-validation.md).

To compare two sources recorded at the same time (for example live sensors against
a replay):

```powershell
cd software\data_processing
..\..\.venv\Scripts\python -m modurehab_motion.compare ..\backend\recordings\<sensors>.jsonl ..\backend\recordings\<replay>.jsonl
```

It prints the bias, mean absolute error, RMSE and maximum difference for each
joint, in degrees.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Page says "Connecting…" | Start the server, and check that the address and port are correct. |
| Page says "Waiting for a movement source" | Start a source and check its terminal for `connected to ws://…`. |
| Arm moves on the wrong side | Check `--side`, and check the IMU mounting directions. |
| Calibration keeps failing | Hold the neutral pose still. Bend the elbow to 90° so the forearm is horizontal. |
| Sensor source shows "No data from the ESP32" | Close the Serial Monitor, check the COM port, and press RST on the board. |
| A phone cannot open the page | Use the "Same Wi-Fi" address the server prints, and allow Python through the firewall. |

## Known limitations

- IMUs without a magnetometer drift in heading, so the angles that depend on
  heading (shoulder, forearm rotation, wrist) need regular recalibration.
- Humeral (upper-arm) rotation is not modelled. The forearm always bends forward.
- The server is for local networks only. It has no login and no encryption, so
  do not expose it to the internet. Remote therapist access needs the planned
  authenticated backend.
- Recordings hold movement data. Keep them out of Git (already ignored) and use
  session codes, not names.

**Wrist from the hand IMU:** with the forearm horizontal, wrist flexion turns
the hand about the vertical axis, which an accelerometer cannot sense. The
angle therefore comes from the gyro and drifts faster than the elbow angle.
Recalibrate often, and prefer a wrist encoder if accuracy matters.
