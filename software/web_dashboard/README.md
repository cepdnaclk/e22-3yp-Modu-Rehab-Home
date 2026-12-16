# Web dashboard

`frontend/` contains the motion simulator pages. They are plain HTML,
JavaScript modules and CSS, with no build step, served by the backend relay
server.

| File | Purpose |
| --- | --- |
| `index.html` | Choose the patient or therapist view. |
| `patient.html`, `js/patient.js` | 3D arm, repetition counter, target gauge and coaching hints. |
| `therapist.html`, `js/therapist.js` | Sources, live angles with quality, charts, exercise setup, calibration and recordings. |
| `js/kinematics.js` | Joint angles → arm directions (a port of `modurehab_motion/kinematics.py`). |
| `js/arm.js`, `js/scene.js` | Three.js arm, body, camera views and smoothing. |
| `js/session.js`, `js/stream.js` | WebSocket connection, choice of main source, shared state. |
| `js/reps.js`, `js/chart.js` | Repetition counter with hysteresis, and the scrolling canvas chart. |
| `vendor/three/` | Three.js r170 (MIT licence), stored locally so the pages work without internet. |

Open the pages through the server (`http://localhost:8000/`), not as files.
Add `?server=ws://<host>:8000/ws/view` to connect to a different server.
See the [motion simulator guide](../../docs/design/motion-simulator.md).
