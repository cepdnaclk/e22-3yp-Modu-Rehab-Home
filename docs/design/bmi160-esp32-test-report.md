# BMI160 bench test with the ESP32-S3

This report records I²C detection and stationary sensor testing for ModuRehab. Results come from the serial logs captured on the physical board.

## Hardware and wiring

- ESP32-S3 N16R8 running Arduino firmware through PlatformIO.
- BMI160 breakout connected over I²C at 100 kHz. The GPIO assignments are defined in [board_config.h](../../firmware/esp32/include/board_config.h).
- Serial Monitor used COM11 at 115200 baud during the test. The COM port can vary by computer.

| BMI160 pin | ESP32-S3 connection |
| --- | --- |
| 3V3 | 3V3 |
| GND | GND |
| SDA | GPIO8 |
| SCL | GPIO9 |
| CS | 3V3 for I²C mode |
| SA0 | GND for address `0x68` |

`VIN`, the interrupt pins, and the auxiliary interface pins were left out of this wiring plan.

## Test sequence and results

1. **I²C detection.** Early scans reported `No I2C devices found`. Loose, unsoldered headers were a suspected contact issue. After the wiring was in place, repeated scans reported exactly one device at `0x68`.
2. **Sensor readout.** The [BMI160 diagnostic](../../firmware/esp32/test/bmi160_diagnostic/main.cpp) checks the chip ID at register `0x00` against `0xD1` and checks that both sensors enter normal mode before streaming. The supplied logs show the stream running. The accelerometer is set to ±2 g and the gyro to ±250°/s. [Bosch BMI160 datasheet](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmi160-ds000.pdf)
3. **Slower output.** The original diagnostic printed roughly ten times per second. Output was reduced to once per second to make the readings easier to follow.
4. **Gyro bias and noise reduction.** The diagnostic gives a two-second warning at startup, then averages 100 readings taken about 20 ms apart with the board held still. It subtracts the resulting per-axis gyro offsets. During normal operation it samples about every 20 ms, averages the latest ten samples (about 200 ms), and prints once per second. The accelerometer retains the gravity reading. The updated diagnostic built successfully in PlatformIO.

| Stationary measurement | Before startup calibration and averaging | Latest calibrated and averaged log |
| --- | --- | --- |
| Z acceleration | 0.990–1.004 g | 0.999–1.001 g |
| Z rotation rate | +0.38 to +0.58°/s | −0.02 to +0.02°/s |
| Rotation rate across all axes | Z showed a steady positive offset | Within ±0.03°/s |

The stationary check passed. Near +1 g on Z is consistent with the sensor resting nearly flat. Small residual X and Y readings can come from slight tilt or sensor offset.

## Reproduce the diagnostic

1. Open `firmware/esp32` in VS Code and connect the ESP32-S3 with a USB data cable.
2. Close any active Serial Monitor with **Ctrl+C**, then select **PlatformIO → Project Tasks → bmi160-diagnostic → General → Upload**.
3. Open **Monitor** at 115200 baud. If needed, press **RST** to rerun startup and capture the chip ID. Keep the module still until `BMI160 ready` appears.
4. Record several lines with the module flat and stationary. Expect roughly +1 g on Z with the same side up and gyro values near zero.

## Pending checks

- **Motion response:** Rotate the board slowly for a few seconds, then hold it on its side. Record the gyro response during motion and its return near zero at rest. Confirm that gravity shifts to the newly vertical accelerometer axis. Brief motion can fall between printed lines.
- **Startup-relative orientation:** A display that starts at roll, pitch, and yaw `(0°, 0°, 0°)` is proposed. It requires estimating orientation and saving the starting pose as the reference. Gravity provides initial roll and pitch, while yaw starts at zero by convention and can drift without a heading reference. The current diagnostic reports acceleration and angular velocity.
