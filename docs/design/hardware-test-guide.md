---
layout: page
title: Hardware test guide
permalink: /design/hardware-test-guide.html
---

# Hardware test guide: motion simulator with the real sensors

A step-by-step procedure to bring up the ESP32-S3 and its sensors and drive the
[motion simulator](motion-simulator.md) from real readings. Work through the
stages in order. **Do not move to the next stage until the "Pass" line of the
current one is true.** Tick the boxes and write the results in the log at the end.

> Development prototype, not a medical device. Test on team members only.
> Keep EMG electrodes off the skin unless your supervisor has approved the
> setup (see the EMG isolation note in the [EMG report](emg-esp32-test-report.md)).

**Commands** below are for Windows PowerShell, from the repository root
(`e22-3yp-Modu-Rehab-Home`).

## What you need

- ESP32-S3 N16R8 board and a USB-C **data** cable (use the port that shows up as a COM port).
- BMI160 breakouts: 3 for the arm (upper arm, forearm, hand) and 1 optional spare/trunk. The fifth stays in the box.
- HX711 with load cell (optional for the simulator; it only feeds a chart).
- EMG module, its +5 V/−5 V supply and the 10 kΩ + 10 kΩ divider (optional, chart only).
- Breadboard, jumper wires (keep each IMU cable short, under ~50 cm; twist SDA and SCL with GND if longer).
- Velcro or elastic straps, and a goniometer for Stage 8.
- Laptop with the project set up (Stage 0).

## Wiring reference

All pins are defined in [`board_config.h`](../../firmware/esp32/include/board_config.h).

**BMI160 breakouts.** Use the `3V3` pin on the breakout, not `VIN`. Tie `CS` to
3V3 (this selects I²C). Leave `INT1`, `INT2`, `OCS`, `SCX`, `SDX` unconnected.

| BMI160 pin | Upper arm (slot 0) | Forearm (slot 1) | Hand (slot 2) | Spare/trunk (slot 3) |
| --- | --- | --- | --- | --- |
| 3V3 | ESP32 3V3 | ESP32 3V3 | ESP32 3V3 | ESP32 3V3 |
| GND | GND | GND | GND | GND |
| CS | 3V3 | 3V3 | 3V3 | 3V3 |
| SDA | GPIO8 | GPIO8 | GPIO10 | GPIO10 |
| SCL | GPIO9 | GPIO9 | GPIO11 | GPIO11 |
| SAO (address) | GND → `0x68` | 3V3 → `0x69` | GND → `0x68` | 3V3 → `0x69` |

Why two buses: a BMI160 only has two addresses, so two chips share bus 0
(GPIO8/9) and two share bus 1 (GPIO10/11). GPIO10/11 are proposed pins and not
yet verified on your board: this guide verifies them in Stage 2.

**HX711** (as in the [HX711 report](hx711-esp32-test-report.md)): `VCC`→3V3, `GND`→GND, `DT`→GPIO4, `SCK`→GPIO5, load cell on `E+ E− A+ A−`.

**EMG** (as in the [EMG report](emg-esp32-test-report.md)): `+VS`→+5 V, `−VS`→−5 V, power `GND`→supply 0 V; `SIG`→10 kΩ→GPIO1 junction→10 kΩ→signal `GND`; signal `GND`→ESP32 `GND`. Electrodes disconnected for bench checks.

**Encoders:** not fitted, nothing to wire. The elbow angle then comes from the two IMUs, and wrist flexion from the hand IMU.

## Stage 0: Software check without hardware (10 min)

Proves the laptop setup works before any wire is touched.

1. Set up Python once. **First `cd` into the repository folder** (the one that contains `software`, `firmware` and `docs`), otherwise the paths below will not be found. The repository may already contain a working `.venv`; if so, skip the `python -m venv` line.
   ```powershell
   cd "D:\Computer Engineering\Semester 5\Third Year Project\e22-3yp-Modu-Rehab-Home"
   python -m venv .venv
   .venv\Scripts\python -m pip install -r software\backend\requirements.txt -r software\data_processing\requirements.txt
   ```
2. Run the automated tests:
   ```powershell
   .venv\Scripts\python -m pytest software\data_processing
   .venv\Scripts\python -m pytest software\backend
   .venv\Scripts\python -m pytest tests\system
   ```
3. Start the server in terminal A, and a **simulated** ESP32 in terminal B:
   ```powershell
   cd software\backend
   ..\..\.venv\Scripts\python -m app
   ```
   ```powershell
   cd software\data_processing
   ..\..\.venv\Scripts\python -m modurehab_motion.sources.sensors --port fake
   ```
4. Open `http://localhost:8000/patient.html` and `http://localhost:8000/therapist.html`.

- [ ] **Pass:** tests pass; after the 5 s countdown + 2 s hold the 3D arm does slow elbow curls on both pages. Stop both programs with Ctrl+C.
  - The simulated ESP32 only holds the neutral pose for its first 6 s. Do **not** press Calibrate again while it runs, or the elbow range will look squashed (restart the source to fix it). Wrist angles show "—" because it has no hand IMU. A `ConnectionResetError WinError 10054` in the server terminal when a page or source closes is harmless.

## Stage 1: Wire and check the IMUs on the bench (30 min)

Do this on the breadboard with the IMUs lying on the table, **not** strapped on.

1. Unplug USB. Wire the **upper-arm** and **forearm** IMUs to bus 0 as in the table (GPIO8/9, SAO to GND and 3V3).
2. Double-check 3V3 and GND are not swapped (a reversed supply can destroy a breakout).
3. Plug in USB. In PlatformIO choose **i2c-scanner → Upload**, then **Monitor** (115200).
   - `platformio.ini` lives in `firmware\esp32`, **not** the repository root. If the PlatformIO sidebar says "You have not yet opened a PlatformIO project", use **PIO Home → Open → Open Project** and pick `firmware\esp32` (or open `firmware\esp32\platformio.ini` in the editor).
   - In **Project Tasks**, expand **i2c-scanner** (not `esp32-s3-n16r8`) and click **General → Upload**, then **General → Monitor**. The same from a terminal in `firmware\esp32`:
     ```powershell
     pio run -e i2c-scanner -t upload
     pio device monitor -e i2c-scanner
     ```
   - If the monitor is blank, press **RST** on the board.
4. The scanner reads bus 0 only.

- [x] **Pass:** it reports exactly two devices, `0x68` and `0x69`. Expected output:
  ```
  Scanning I2C bus...
  I2C device found at 0x68
  I2C device found at 0x69
  Scan complete: 2 device(s) found
  ```
- If one is missing: re-seat the wire, check SAO and CS, and re-check the solder joints. A single missing device usually means SAO or SDA/SCL on that board.

Close the Serial Monitor (Ctrl+C) before the next stage: only one program can use the COM port.

## Stage 2: Flash the motion-stream firmware and check the stream (30 min)

1. Wire the **hand** IMU to bus 1 (GPIO10/11, SAO to GND). Optionally add the spare on bus 1 (SAO to 3V3).
2. In PlatformIO select the default environment **esp32-s3-n16r8** → **Upload**. If it will not upload, hold **BOOT**, tap **RST**, release **BOOT**, and retry.
3. Open **Monitor** (115200). Keep the board still for 2 s after reset. The LED is **blue** while calibrating the gyros and **green** when streaming. Red means no IMU found.
4. Read the `#` lines at start-up.
   - The `#` lines are printed only in the first 1 to 2 s after reset. The ESP32-S3 USB connection drops and reconnects on reset, so the monitor often attaches too late and you only see `{"t":…}` data lines. That is normal. Pressing **RST** with the monitor open does not reliably bring them back.
   - If you miss them, use the data itself as proof: a slot with numbers is an IMU that was found, and `null` means not found or not fitted (slot 3 is `null` when no spare is wired). So Pass 1 is satisfied by Pass 2.
   - The LED turns **blue** again whenever the board reboots, including when you close the monitor. Keep it still about 3 s and it returns to green. If it stays blue for more than about 5 s, something is wrong.
   - `enc` showing `null` and `force_raw` showing `0` is expected when no encoders or load cell are connected.

- [x] **Pass 1:** you see `BMI160 upper arm at 0x68 ready`, `forearm at 0x69 ready` and `hand at 0x68 ready` (or, if the `#` lines were missed, slots 0, 1 and 2 all contain numbers).
- [x] **Pass 2:** one `{"t":…}` line about every 20 ms (50 Hz), with a 6-number array for slots 0, 1 and 2 (`null` for unused slots).
- [x] **Pass 3 (stationary):** for each IMU the accelerometer magnitude `sqrt(ax²+ay²+az²)` is about **1.0 g** (0.97 to 1.03) and the gyro values are within about ±0.5°/s.
- [x] **Pass 4 (motion):** tilt one IMU 90° and the gravity reading moves to another axis. Pick one IMU up and turn it: only its gyro numbers change.
- If the hand IMU is `not found` but the other two work, suspect GPIO10/11. Try other free pins (not 0, 3, 19, 20, 35–37, 43–46, 48) in `board_config.h`, re-flash and repeat.
- If the first IMU on bus 1 shows `not found` only after a while, shorten that cable.

Optional: add the HX711 and EMG, and confirm `force_raw` changes when you press the load cell and `emg_mv` is about 60 to 80 mV at rest and rises on a flex. They only feed charts, so a failure here does not block Stage 3.

Close the Serial Monitor again.

## Stage 3: Find the COM port

1. Open **Device Manager → Ports (COM & LPT)**. Note the entry for the ESP32 (for example `COM11`). Unplug and replug to confirm which one it is.
   - The board appears as `USB Serial Device (COMn)`. On the first bench it was `COM4`. The PlatformIO monitor also prints it (`Terminal on COM4`).
2. The port number can change when you use another USB socket. Use your own number wherever the guide shows `COM11`.

## Stage 4: Start the simulator

Use three terminals. Leave them running.

**Terminal A, server** (from `software\backend`):
```powershell
..\..\.venv\Scripts\python -m app
```
It prints the addresses to open. If a phone or second laptop cannot connect, allow Python through Windows Firewall for private networks.

**Pages:** open `http://localhost:8000/patient.html` and `http://localhost:8000/therapist.html`.

**Terminal B, sensor source** (from `software\data_processing`), replacing `COM11`:
```powershell
..\..\.venv\Scripts\python -m modurehab_motion.sources.sensors --port COM11 --side right --hand-imu 2 --session hw-test-01
```
Use `--side left` for the left arm, and drop `--hand-imu 2` if the hand IMU is not fitted. Never put a person's name in `--session`.

- [x] **Pass:** Terminal B prints a countdown, and the therapist view shows source "sensors" as live. Terminal A prints `source connected: sensors`.
- If it says `No data from the ESP32`: close the Serial Monitor, check the COM number, press **RST**.
- With the IMUs lying flat on the table, Terminal B may print `Calibration failed: upper-arm IMU chip must face away from the body ... Retrying.` several times. That is expected off the body. It retries by itself and finishes with `Calibrated - streaming joint angles`. Stage 5 shows how to hold the IMUs so it passes first time.

## Stage 5: Static orientation check (off the body)

Before strapping on, hold the IMUs in the mounting directions and confirm the model looks right. Each IMU has an axis drawing on the board; use it.

Mounting rules (these must match the code):

| IMU | X axis points | Chip faces |
| --- | --- | --- |
| Upper arm | Down the arm, toward the elbow | Away from the body (outer side of the arm) |
| Forearm | Toward the hand | Any (rotation around the forearm is fine) |
| Hand | Toward the fingers | Away from the palm (back of the hand) |

1. Hold the three IMUs together in the neutral pose layout: upper arm hanging, forearm horizontal and forward, hand straight.
2. Let the source calibrate (Stage 6). Then tilt the "forearm" IMU up and down.

- [x] **Pass:** the model's elbow follows the tilt in the correct direction.
- If an angle moves the wrong way, the IMU is mounted rotated: fix the mounting (do not change the code first).

**Finding the X axis.** Look at the **top face** (the chip side) of the breakout, next to the small square chip or in a corner, for a small silkscreen drawing with **X** and **Y** arrows. Use a lamp or a phone camera zoomed in. If the board has no drawing, use the chip's pin-1 dot as a reference and find the direction by test: tilt the IMU while watching the model, and when the model moves the right way, mark that edge with tape as "toward the hand".

**Worked example (first bench session).** Tilting the forearm IMU down made the model's forearm go **up**. Cause: the forearm IMU's X axis pointed toward the elbow. Fix: turn the board 180° flat (like turning a page around on a table) so X points toward the hand, press **Calibrate**, test again. Always re-calibrate after re-mounting, because a calibration made before the turn stays inverted. Mark the correct "toward the hand" edge with tape so you mount it the same way every time. Then check the upper arm and hand IMUs against the table above.

## Stage 6: Strap on and calibrate

1. Strap the IMUs on firmly: upper arm on the outer side, forearm on the back of the forearm, hand on the back of the hand. Route the wires so they do not tug.
2. **Neutral pose:** upper arm relaxed and vertical at your side, elbow bent to **90°**, forearm pointing straight forward and horizontal, thumb up, wrist straight.
3. When the countdown ends, hold still for 2 s. Press **Calibrate** on either page to repeat it at any time.

- [ ] **Pass:** the banner reports calibrated. In the neutral pose the therapist view shows elbow ≈ 90°, shoulder ≈ 0°, forearm rotation ≈ 0°, wrist ≈ 0° (within a few degrees).
- If calibration fails with "forearm is not horizontal", bend the elbow to 90° and keep the forearm level. If it says the upper-arm chip must face away from the body, flip the upper-arm IMU.

## Stage 7: Functional movement checks

Move slowly (about 3 s per movement). Compare the 3D arm with your real arm. Signs are from the [protocol](motion-protocol.md).

| # | Movement | Expected on the therapist view | Pass |
| --- | --- | --- | --- |
| 1 | Elbow curl from 90° to about 140° and back | `elbow_flex` rises above 90 and returns | [ ] |
| 2 | Straighten the elbow | `elbow_flex` goes toward 0 | [ ] |
| 3 | Raise the arm forward | `shoulder_flex` positive | [ ] |
| 4 | Raise the arm sideways | `shoulder_abd` positive | [ ] |
| 5 | Turn the palm up (supination) | `forearm_rot` positive | [ ] |
| 6 | Turn the palm down (pronation) | `forearm_rot` negative | [ ] |
| 7 | Bend the wrist toward the palm | `wrist_flex` positive | [ ] |
| 8 | Bend the wrist back (extension) | `wrist_flex` negative | [ ] |
| 9 | Tilt the hand toward the little finger | `wrist_dev` positive (ulnar) | [ ] |
| 10 | Stay completely still for 10 s | Angles stay steady (jitter of a few tenths of a degree) | [ ] |

Then check the exercise tools: set an exercise on the therapist view (for example elbow curl, low 30, high 100) and confirm the patient view counts repetitions, and that **Download** gives a recording.

Expected limits: wrist angles drift faster than the elbow angle, and shoulder and forearm rotation drift with time (no magnetometer). Recalibrate every few minutes in long sessions.

## Stage 8: Accuracy, repeatability, delay

Follow [`tests/sensors/simulator-validation.md`](../../tests/sensors/simulator-validation.md):

- **Static accuracy** against a goniometer for elbow, wrist and forearm angles (5 repeats each).
- **Repeatability and drift:** hold the elbow at 90° for 30 s, then repeat for 5 minutes to measure heading drift.
- **Delay:** film a stopwatch and the screen. Target under 150 ms.

## Stage 9: Failure behaviour

| Action | Expected | Pass |
| --- | --- | --- |
| Unplug one IMU wire while running | That joint greys out; the others keep moving; no crash | [ ] |
| Unplug the ESP32 USB | The source prints "No data from the ESP32" and the page marks the source as stale | [ ] |
| Re-plug and press **RST**, rerun the source | It reconnects and recalibrates | [ ] |
| Stop the source (Ctrl+C) | The arm greys out within about 1.5 s | [ ] |
| Stop the server | Pages show Offline, then reconnect when it restarts | [ ] |

## Troubleshooting

| Symptom | Likely cause and fix |
| --- | --- |
| Scanner finds nothing | Wrong SDA/SCL, no 3V3/GND, or unsoldered or loose headers. Re-seat and re-check the solder. |
| Only `0x68` found | The second IMU's SAO is not tied to 3V3. |
| Upload fails | Use a data cable. Hold **BOOT**, tap **RST**, retry. Close the Serial Monitor. |
| Source cannot open the port | Another program (Serial Monitor) holds it. Close it. |
| Page says "Waiting for a movement source" | The source terminal is not running or is on the wrong server address (`--server ws://<address>:8000`). |
| Calibration keeps failing | Hold the pose still, forearm level, upper-arm chip facing outward. |
| Elbow reads wrong but moves correctly | Re-run calibration in the true neutral pose. |
| Angle moves the wrong way | The IMU is rotated on the strap. Re-mount it per Stage 5. |
| Arm slowly rotates while still | Heading drift. Press **Calibrate**, or send `b` over the serial port (sensors still) to redo the gyro bias. |
| `hand ... not found` | GPIO10/11 wiring, SAO, or the pins clash on your board. |
| PlatformIO says "You have not yet opened a PlatformIO project" | Open the `firmware\esp32` folder (where `platformio.ini` is), not the repository root. |
| No `#` lines in the monitor | Normal: the monitor attaches after reset. Judge by the data lines (Stage 2). |
| LED turns blue after closing the monitor | The board rebooted and is recalibrating. Keep it still about 3 s; it returns to green. |
| `Calibration failed: upper-arm IMU chip must face away` while IMUs lie flat | Expected off the body; hold the IMUs in the neutral layout (Stage 5). |

## Results log

| Date | Tester | Stage | Result | Notes |
| --- | --- | --- | --- | --- |
| 2026-12-16 | team member | 1 | Pass | Scanner found `0x68` and `0x69` on bus 0. |
| 2026-12-16 | team member | 2 | Pass | 3 IMUs streaming at 50 Hz, spare slot `null`; `#` start-up lines missed (monitor attached late), data used as proof. |
| 2026-12-16 | team member | 3 | Done | ESP32 on `COM4`. |
| 2026-12-16 | team member | 4 | Pass | Server and sensor source connected; calibrated after retries (IMUs were flat on the table). |
| 2026-12-16 | team member | 5 | Pass | Forearm direction was reversed; fixed by turning the IMU 180° so X points toward the hand. Stage 6 onward not started. |
| | | | | |
