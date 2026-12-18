#pragma once

#include <Arduino.h>
#include <Wire.h>

namespace modurehab {

// Minimal BMI160 driver over I2C (accelerometer + gyroscope).
// Register usage follows the Bosch BMI160 datasheet and the bench-tested
// firmware/esp32/test/bmi160_diagnostic sketch.
class Bmi160 {
 public:
  // Ranges chosen for arm movement: +-4 g and +-500 deg/s.
  static constexpr float kAccelLsbPerG = 8192.0f;
  static constexpr float kGyroLsbPerDps = 65.6f;

  explicit Bmi160(uint8_t address, TwoWire& wire = Wire) : address_(address), wire_(wire) {}

  // Checks the chip ID, configures ranges and powers both sensors on.
  bool begin();

  // Averages `samples` readings (sensor must be still) to remove gyro offset.
  bool calibrateGyro(uint16_t samples = 100, uint16_t intervalMs = 20);

  // Reads one sample: acceleration in g, rotation rate in deg/s (bias removed).
  bool read(float accelG[3], float gyroDps[3]);

  uint8_t address() const { return address_; }
  bool ready() const { return ready_; }

 private:
  bool readRegisters(uint8_t reg, uint8_t* data, size_t count);
  bool writeRegister(uint8_t reg, uint8_t value);
  bool readRaw(int16_t accel[3], int16_t gyro[3]);

  uint8_t address_;
  TwoWire& wire_;
  bool ready_ = false;
  float gyroBias_[3] = {0, 0, 0};
};

}  // namespace modurehab
