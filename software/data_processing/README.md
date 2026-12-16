# Data processing: motion pipeline

`modurehab_motion` turns camera landmarks or wearable-sensor readings into
joint angles for the [motion simulator](../../docs/design/motion-simulator.md),
and sends them to the relay server using the
[motion protocol](../../docs/design/motion-protocol.md).

| Module | Purpose |
| --- | --- |
| `protocol.py` | Joint names, limits, neutral pose, and building and validating messages. |
| `angles.py` | Vector geometry for shoulder, elbow, forearm-rotation and wrist angles. Shared by every source. |
| `kinematics.py` | Joint angles → 3D points (used for tests; mirrored by the 3D viewer). |
| `camera_model.py` | MediaPipe pose and hand landmarks → joint angles plus quality. |
| `fusion.py` | Quaternions and the Madgwick accelerometer + gyroscope filter. |
| `sensor_model.py` | ESP32 packets (IMUs and encoders) → joint angles, with calibration. |
| `filters.py` | One Euro smoothing filter. |
| `calibration.py` | Neutral-pose countdown, hold and offsets. |
| `publisher.py` | WebSocket client that reconnects and receives commands. |
| `compare.py` | Compares two recordings (for example camera against sensors), joint by joint. |
| `sources/` | Runnable sources: `camera`, `sensors` (including `--port fake`), `demo` and `replay`. |

Run commands from this folder, after the one-time setup described in the
simulator guide:

```powershell
..\..\.venv\Scripts\python -m modurehab_motion.sources.camera --side right --preview
..\..\.venv\Scripts\python -m pytest
```

`models/` holds the MediaPipe model files, which are downloaded on first use
and ignored by Git.
