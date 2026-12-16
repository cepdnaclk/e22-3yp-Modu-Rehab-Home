# Backend: motion relay server

The current backend is the relay server for the
[motion simulator](../../docs/design/motion-simulator.md). It receives joint
angles from pose sources and forwards them to the patient and therapist pages.
It also records every source connection and replays recordings.

| Endpoint | Purpose |
| --- | --- |
| `WS /ws/publish?source=camera\|sensors\|demo\|replay` | Pose sources send `pose` and `status` messages and receive `calibrate` commands. |
| `WS /ws/view` | Pages receive poses and status, and send `calibrate`, `exercise` and `reset_reps`. |
| `GET /api/status` | Connected sources, viewers, recording and replay state, current exercise. |
| `GET /api/recordings`, `GET /api/recordings/{name}` | List and download recordings (`.jsonl`). |
| `POST /api/replay`, `POST /api/replay/stop` | Replay a recording to every page. |
| `/` | Serves `../web_dashboard/frontend/`. |

```powershell
..\..\.venv\Scripts\python -m app            # from software/backend; port 8000
..\..\.venv\Scripts\python -m pytest         # server tests
```

Recordings go to `recordings/`, which Git ignores. Set
`MODUREHAB_RECORDINGS=<folder>` to store them elsewhere, or
`MODUREHAB_RECORD=0` to turn recording off.

The server has no authentication and is meant for a trusted local network
only. Accounts, persistent session storage and remote access remain planned
work; see [the planned software architecture](../../docs/design/software-architecture.md).
