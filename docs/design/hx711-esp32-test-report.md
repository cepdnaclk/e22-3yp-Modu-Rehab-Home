# HX711 load cell bench test with the ESP32-S3

The ESP32-S3 received 31 raw readings from the HX711 during this ModuRehab bench test. The readings started near −568,000 counts. A controlled test with a known weight is pending.

## Hardware and wiring

- ESP32-S3 N16R8 running Arduino firmware through PlatformIO.
- HX711 breakout connected to a four-wire load cell.
- Serial Monitor used COM11 at 115200 baud (8-N-1).

| HX711 pin | ESP32-S3 connection |
| --- | --- |
| `VCC` | `3V3` for a single-supply breakout rated for 3.3 V |
| `GND` | `GND` |
| `DT` / `DOUT` | GPIO4 |
| `SCK` / `CLK` | GPIO5 |

| Load cell wire function | HX711 terminal |
| --- | --- |
| Excitation positive | `E+` |
| Excitation negative | `E-` |
| Signal positive | `A+` |
| Signal negative | `A-` |

## Test sequence and results

1. **Firmware build.** The [HX711 diagnostic](../../firmware/esp32/test/hx711_diagnostic/main.cpp) built successfully under the `hx711-diagnostic` PlatformIO environment. It uses the bogde HX711 library and prints raw counts about once per second.
2. **Serial readout.** The first six readings ranged from −568,227 to −568,105 counts. The full log ranged from −627,601 to −422,342 counts and ended at −568,715 counts, near the initial level.
3. **Interpretation.** This confirms that the ESP32-S3 received data from the HX711. A negative raw count can occur before taring. Since the log gives no load timing or known mass, the jumps cannot be attributed to a specific load.

## Reproduce the diagnostic

1. Open `firmware/esp32` in VS Code, then connect the ESP32-S3 by USB.
2. Close any active Serial Monitor with **Ctrl+C**. Select **PlatformIO → Project Tasks → hx711-diagnostic → General → Upload**.
3. Open **Monitor** under the same environment at 115200 baud. Look for `HX711 raw counts` lines.

## Serial Monitor readings

Samples are listed in the order captured on COM11.

```text
HX711 raw counts: -568171
HX711 raw counts: -568227
HX711 raw counts: -568205
HX711 raw counts: -568125
HX711 raw counts: -568145
HX711 raw counts: -568105
HX711 raw counts: -567971
HX711 raw counts: -567193
HX711 raw counts: -567700
HX711 raw counts: -567813
HX711 raw counts: -567890
HX711 raw counts: -567887
HX711 raw counts: -567818
HX711 raw counts: -567789
HX711 raw counts: -568194
HX711 raw counts: -568091
HX711 raw counts: -627601
HX711 raw counts: -439957
HX711 raw counts: -422342
HX711 raw counts: -471311
HX711 raw counts: -579268
HX711 raw counts: -567574
HX711 raw counts: -568801
HX711 raw counts: -494550
HX711 raw counts: -493530
HX711 raw counts: -572705
HX711 raw counts: -598101
HX711 raw counts: -500817
HX711 raw counts: -517306
HX711 raw counts: -570162
HX711 raw counts: -568715
```

## Pending checks

- **Known weight and repeatability.** Mount the load cell, record five unloaded readings, apply a known weight below the rated capacity, and record five settled readings. Remove the weight and record five more. Repeat to check whether the loaded reading and unloaded baseline are consistent.
- **Tare and calibration.** Use the unloaded average as zero. Divide the change in average counts by the known mass in grams to get counts per gram. Verify the conversion with another known mass.
