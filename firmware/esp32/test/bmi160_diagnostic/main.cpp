#include <Arduino.h>
#include <Wire.h>

#include "board_config.h"

namespace {
constexpr uint8_t kAddress = 0x68;
constexpr uint8_t kCommand = 0x7E;
constexpr unsigned long kSampleMs = 20;
constexpr unsigned long kPrintMs = 1000;
constexpr size_t kWindowSamples = 200 / kSampleMs;
constexpr size_t kCalibrationSamples = 2000 / kSampleMs;

struct Sample {
  int16_t gyro[3];
  int16_t accel[3];
};

bool sensorReady = false;
float gyroBias[3]{};
Sample window[kWindowSamples]{};
size_t sampleCount = 0;
size_t nextSample = 0;
unsigned long lastSampleMs = 0;
unsigned long lastPrintMs = 0;

bool readRegisters(uint8_t reg, uint8_t* data, size_t count) {
  Wire.beginTransmission(kAddress);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0 ||
      Wire.requestFrom(kAddress, count) != count) {
    return false;
  }

  for (size_t i = 0; i < count; ++i) {
    data[i] = static_cast<uint8_t>(Wire.read());
  }
  return true;
}

bool writeRegister(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(kAddress);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

int16_t readAxis(const uint8_t* bytes) {
  return static_cast<int16_t>(bytes[0] | (uint16_t(bytes[1]) << 8));
}

bool readSample(Sample& sample) {
  uint8_t data[12];
  if (!readRegisters(0x0C, data, sizeof(data))) {
    return false;
  }
  for (size_t axis = 0; axis < 3; ++axis) {
    sample.gyro[axis] = readAxis(data + axis * 2);
    sample.accel[axis] = readAxis(data + 6 + axis * 2);
  }
  return true;
}

bool calibrateGyro() {
  Serial.println("Keep the BMI160 still: gyro calibration starts in 2 seconds");
  delay(2000);
  int32_t sums[3]{};
  for (size_t i = 0; i < kCalibrationSamples; ++i) {
    delay(kSampleMs);
    Sample sample;
    if (!readSample(sample)) {
      return false;
    }
    for (size_t axis = 0; axis < 3; ++axis) {
      sums[axis] += sample.gyro[axis];
    }
  }
  for (size_t axis = 0; axis < 3; ++axis) {
    gyroBias[axis] = static_cast<float>(sums[axis]) / kCalibrationSamples;
  }
  return true;
}
}  // namespace

void setup() {
  Serial.begin(115200);
  delay(2000);

  if (!Wire.begin(modurehab::board::kI2cSdaPin,
                  modurehab::board::kI2cSclPin,
                  modurehab::board::kI2cFrequencyHz)) {
    Serial.println("I2C initialization failed");
    return;
  }

  uint8_t chipId = 0;
  if (!readRegisters(0x00, &chipId, 1)) {
    Serial.println("Could not read BMI160 chip ID");
    return;
  }
  Serial.printf("Chip ID: 0x%02X (expected 0xD1)\n", unsigned(chipId));
  if (chipId != 0xD1) {
    return;
  }

  // Use ±2 g and ±250 degrees/second.
  if (!writeRegister(0x41, 0x03) ||
      !writeRegister(0x43, 0x03) ||
      !writeRegister(kCommand, 0x11)) {
    Serial.println("BMI160 configuration failed");
    return;
  }
  delay(10);

  if (!writeRegister(kCommand, 0x15)) {
    Serial.println("Could not enable the gyroscope");
    return;
  }
  delay(100);

  uint8_t powerStatus = 0;
  if (!readRegisters(0x03, &powerStatus, 1) ||
      (powerStatus & 0x3C) != 0x14) {
    Serial.println("BMI160 power-mode check failed");
    return;
  }
  sensorReady = calibrateGyro();
  Serial.println(sensorReady ? "BMI160 ready" : "Gyro calibration failed; reset to retry");
  lastSampleMs = lastPrintMs = millis();
}

void loop() {
  delay(1);
  if (!sensorReady) {
    return;
  }

  const unsigned long now = millis();
  if (now - lastSampleMs < kSampleMs) {
    return;
  }
  lastSampleMs = now;

  if (readSample(window[nextSample])) {
    nextSample = (nextSample + 1) % kWindowSamples;
    if (sampleCount < kWindowSamples) {
      ++sampleCount;
    }
  } else {
    sampleCount = 0;
    nextSample = 0;
  }

  if (now - lastPrintMs < kPrintMs) {
    return;
  }
  lastPrintMs = now;
  if (sampleCount < kWindowSamples) {
    Serial.println("BMI160 sample window incomplete");
    return;
  }

  float accel[3]{};
  float gyro[3]{};
  for (const Sample& sample : window) {
    for (size_t axis = 0; axis < 3; ++axis) {
      accel[axis] += sample.accel[axis];
      gyro[axis] += sample.gyro[axis];
    }
  }
  for (size_t axis = 0; axis < 3; ++axis) {
    accel[axis] /= kWindowSamples * 16384.0f;
    gyro[axis] = (gyro[axis] / kWindowSamples - gyroBias[axis]) / 131.2f;
  }

  Serial.printf("Accel [g] X=%+.3f Y=%+.3f Z=%+.3f | "
                "Gyro [deg/s] X=%+.2f Y=%+.2f Z=%+.2f\n",
                accel[0], accel[1], accel[2], gyro[0], gyro[1], gyro[2]);
}
