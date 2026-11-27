# MD0437 EMG bench and muscle response test

The ModuRehab ESP32-S3 recorded a repeatable rise in the MD0437 signal during gentle flexes. The highest GPIO1 reading was **769 mV**. The operator confirmed that the peaks coincided with flexes and that the sustained near-zero readings began after the EMG supply was disconnected.

## Hardware and wiring

| Connection | Test configuration |
| --- | --- |
| EMG `+VS` | GPS-2303 `CH1 +` at +5 V |
| EMG power `GND` | `CH1 −`, the 0 V midpoint in Series Tracking |
| EMG `−VS` | GPS-2303 `CH2 −` at −5 V |
| EMG `SIG` | Through a 10 kΩ resistor to the GPIO1 junction |
| GPIO1 junction | Through a second 10 kΩ resistor to EMG signal `GND` |
| EMG signal `GND` | ESP32-S3 `GND` |
| ESP32-S3 | Laptop USB for power and serial monitoring |

The equal resistors nominally halve the signal before it reaches GPIO1. All reported serial voltages are measured at GPIO1. The operator reported that a biomedical supervisor reviewed the assembled setup for skin contact and that the clip mapping was confirmed. The color-to-lead mapping was not recorded. Keep electrodes disconnected during bench checks. These voltage tests do not establish electrical isolation or leakage-current compliance.

## Test sequence and results

| Check | Observed result |
| --- | --- |
| Split supply | Operator verified the positive and negative rails with a multimeter. |
| Idle divider voltage before GPIO1 connection | 76 mV on the multimeter with the electrode cable unplugged. |
| Idle voltage with GPIO1 connected | First serial run was 64–69 mV. In a subsequent comparison, the meter read 74 mV and 30 serial readings averaged 67 mV (61–81 mV). |
| Divider response to ESP32 `3V3` | 1624, 1624, 1623, 1624, 1624, and 1625 mV. The EMG output was disconnected from the divider for this check. |
| Muscle response | Several readings returned toward roughly 150–230 mV after flex peaks. Maximum recorded value was 769 mV. |
| EMG power disconnected | Readings dropped to 0 mV and stayed near zero, with one 1 mV reading. |

## Run the bench diagnostic

1. Open `firmware/esp32` in VS Code. Leave the electrode cable unplugged and verify the divider and power wiring.
2. Close any active Serial Monitor with **Ctrl+C**. Select **PlatformIO → Project Tasks → emg-adc-diagnostic → General → Upload**.
3. Open **Monitor** at **115200 baud**. The [diagnostic](../../firmware/esp32/test/emg_adc_diagnostic/main.cpp) averages 32 ADC readings and prints the GPIO1 voltage about once per second.

## Recorded muscle test readings

The 46 powered readings below are in terminal order, in mV at GPIO1. The operator confirmed that peaks corresponded to flexes. Individual phase boundaries were not recorded.

```text
204, 219, 218, 213, 231, 246, 305, 477, 672, 730
227, 214, 222, 221, 211, 277, 485, 312, 277, 190
159, 179, 557, 455, 429, 412, 172, 158, 163, 151
185, 175, 170, 188, 178, 166, 769, 547, 183, 260
502, 373, 186, 177, 439, 179
```

The subsequent near-zero readings belong to the power-off phase and are excluded from the resting baseline.

## Pending checks

- Record a labeled rest–flex–rest sequence with the approved setup to quantify the resting baseline and response across repetitions.
- Record the reference and active lead labels for the exact electrode cable used.
- The log supports basic flex detection. It reports an EMG envelope voltage and provides no calibrated measurement of muscle force.
