#pragma once

#include <Arduino.h>

namespace modurehab::board {

// Verified on the physical YD-style ESP32-S3 N16R8 board.
inline constexpr uint8_t kRgbLedPin = 48;

// Shared sensor I2C bus. A BMI160 at 0x68 was detected and read on this bus.
inline constexpr uint8_t kI2cSdaPin = 8;
inline constexpr uint8_t kI2cSclPin = 9;
inline constexpr uint32_t kI2cFrequencyHz = 100000;

// Motion IMUs on the shared I2C bus (BMI160 SA0 pin selects the address).
inline constexpr uint8_t kImuUpperArmAddress = 0x68;  // SA0 -> GND (bench tested)
inline constexpr uint8_t kImuForearmAddress = 0x69;   // SA0 -> 3V3

// Second I2C bus (ESP32-S3 has two controllers) for the hand and trunk IMUs:
// a BMI160 only has two addresses, so more than two IMUs need another bus.
// PROPOSED pins: not yet verified on the board; change them if they clash.
inline constexpr int8_t kI2c1SdaPin = 10;
inline constexpr int8_t kI2c1SclPin = 11;  // set both to -1 to disable bus 1
inline constexpr uint8_t kImuHandAddress = 0x68;   // bus 1, SA0 -> GND
inline constexpr uint8_t kImuTrunkAddress = 0x69;  // bus 1, SA0 -> 3V3 (spare/optional)

// HX711 load-cell amplifier, as wired in the HX711 bench test.
inline constexpr uint8_t kHx711DataPin = 4;
inline constexpr uint8_t kHx711ClockPin = 5;

// MD0437 EMG output through the 10 kOhm / 10 kOhm divider, as in the EMG test.
inline constexpr uint8_t kEmgPin = 1;

// Quadrature joint encoders: -1 = not assigned yet. Assign once the encoder
// type, supply voltage and pull-ups are confirmed (avoid GPIO 0, 3, 19, 20,
// 35-37, 43-46 and 48; see docs/design/esp32-s3-board-validation.md).
inline constexpr int8_t kElbowEncoderPinA = -1;
inline constexpr int8_t kElbowEncoderPinB = -1;
inline constexpr int8_t kWristEncoderPinA = -1;
inline constexpr int8_t kWristEncoderPinB = -1;

}  // namespace modurehab::board
