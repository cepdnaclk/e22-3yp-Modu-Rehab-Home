# Motion simulator validation procedure

The automated tests prove the maths is consistent. These checks measure how
accurate the angles are on a real person. Run them on team members only.
Testing with patients needs institutional approval first.

**Equipment:**
- a 12-inch plastic goniometer;
- a table and chair;
- the simulator running (see `docs/design/motion-simulator.md`);
- the therapist view open, to read the live angles.

## 1. Static accuracy (sensors)

**Why:** this shows how many degrees each source is off at known angles.

1. Calibrate in the neutral pose.
2. For each target angle, one person holds the arm still. A second person
   measures it with the goniometer, then reads the live angle on the therapist
   view after 2 s.
3. Repeat each target 5 times, re-positioning the arm between tries.

| Joint | Target (goniometer) | Simulator readings (×5) | Mean | Error (mean − target) |
| --- | --- | --- | --- | --- |
| Elbow flexion | 0° | | | |
| Elbow flexion | 45° | | | |
| Elbow flexion | 90° | | | |
| Elbow flexion | 120° | | | |
| Wrist flexion | −45° (extension) | | | |
| Wrist flexion | 0° | | | |
| Wrist flexion | 45° | | | |
| Forearm rotation | −60° (pronation) | | | |
| Forearm rotation | 0° | | | |
| Forearm rotation | 60° (supination) | | | |

Report the setup with the results: sensor strap positions and orientations, and the elapsed time since calibration.

## 2. Repeatability

Calibrate, hold the elbow at 90° for 30 s, and download the recording from the
therapist view. The standard deviation of `elbow_flex` is the jitter. The
change between the first and last 5 s is the drift. For sensors, also repeat
this over 5 minutes to measure IMU heading drift.

## 3. Delay

Put a phone showing a stopwatch with milliseconds next to the sensor wearer, and film
both the stopwatch and the therapist view with a second phone. Move the arm
sharply and compare when the real arm and the 3D arm start moving. The target
is under 150 ms. The therapist view also shows the source→server part of the
delay for each source.

## 4. Failure behaviour

| Action | Expected |
| --- | --- |
| Unplug one IMU | That joint turns grey; the other joints keep moving. |
| Stop the source program | The arm greys out within 1.5 s; the source shows "disconnected". |
| Stop the server | The pages show "Offline", then reconnect automatically when it restarts. |
| Unplug the ESP32 USB | The sensor source reports "No data from the ESP32". |

## 5. Sensors vs a reference (optional)

Record a session with the sensors, replay it, and compare the two recordings
(or compare against another reference you trust):

```powershell
cd software\data_processing
..\..\.venv\Scripts\python -m modurehab_motion.compare <sensors>.jsonl <replay>.jsonl
```

The goniometer measurements from section 1 decide which one is right.
