#include "bmi160.h"

namespace modurehab {
namespace {
constexpr uint8_t kRegChipId = 0x00;
constexpr uint8_t kRegPmuStatus = 0x03;
constexpr uint8_t kRegData = 0x0C;  // gyro X/Y/Z then accel X/Y/Z, little endian
constexpr uint8_t kRegAccRange = 0x41;
constexpr uint8_t kRegGyrRange = 0x43;
constexpr uint8_t kRegCommand = 0x7E;
constexpr uint8_t kChipId = 0xD1;
constexpr uint8_t kAccRange4g = 0x05;
constexpr uint8_t kGyrRange500 = 0x02;
constexpr uint8_t kCmdAccNormal = 0x11;
constexpr uint8_t kCmdGyrNormal = 0x15;

int16_t toInt16(const uint8_t* bytes) {
  return static_cast<int16_t>(bytes[0] | (uint16_t(bytes[1]) << 8));
}
}  // namespace

bool Bmi160::readRegisters(uint8_t reg, uint8_t* data, size_t count) {
  wire_.beginTransmission(address_);
  wire_.write(reg);
  if (wire_.endTransmission(false) != 0 || wire_.requestFrom(address_, count) != count) {
    return false;
  }
  for (size_t i = 0; i < count; ++i) {
    data[i] = static_cast<uint8_t>(wire_.read());
  }
  return true;
}

bool Bmi160::writeRegister(uint8_t reg, uint8_t value) {
  wire_.beginTransmission(address_);
  wire_.write(reg);
  wire_.write(value);
  return wire_.endTransmission() == 0;
}

bool Bmi160::begin() {
  ready_ = false;
  uint8_t id = 0;
  if (!readRegisters(kRegChipId, &id, 1) || id != kChipId) {
    return false;
  }
  if (!writeRegister(kRegAccRange, kAccRange4g) || !writeRegister(kRegGyrRange, kGyrRange500) ||
      !writeRegister(kRegCommand, kCmdAccNormal)) {
    return false;
  }
  delay(10);
  if (!writeRegister(kRegCommand, kCmdGyrNormal)) {
    return false;
  }
  delay(100);
  uint8_t pmu = 0;
  if (!readRegisters(kRegPmuStatus, &pmu, 1) || (pmu & 0x3C) != 0x14) {
    return false;  // accelerometer and gyroscope must both report normal mode
  }
  ready_ = true;
  return true;
}

bool Bmi160::readRaw(int16_t accel[3], int16_t gyro[3]) {
  uint8_t data[12];
  if (!readRegisters(kRegData, data, sizeof(data))) {
    return false;
  }
  for (int axis = 0; axis < 3; ++axis) {
    gyro[axis] = toInt16(data + axis * 2);
    accel[axis] = toInt16(data + 6 + axis * 2);
  }
  return true;
}

bool Bmi160::calibrateGyro(uint16_t samples, uint16_t intervalMs) {
  if (!ready_ || samples == 0) {
    return false;
  }
  int32_t sums[3] = {0, 0, 0};
  for (uint16_t i = 0; i < samples; ++i) {
    delay(intervalMs);
    int16_t accel[3], gyro[3];
    if (!readRaw(accel, gyro)) {
      return false;
    }
    for (int axis = 0; axis < 3; ++axis) {
      sums[axis] += gyro[axis];
    }
  }
  for (int axis = 0; axis < 3; ++axis) {
    gyroBias_[axis] = static_cast<float>(sums[axis]) / samples;
  }
  return true;
}

bool Bmi160::read(float accelG[3], float gyroDps[3]) {
  if (!ready_) {
    return false;
  }
  int16_t accel[3], gyro[3];
  if (!readRaw(accel, gyro)) {
    return false;
  }
  for (int axis = 0; axis < 3; ++axis) {
    accelG[axis] = accel[axis] / kAccelLsbPerG;
    gyroDps[axis] = (gyro[axis] - gyroBias_[axis]) / kGyroLsbPerDps;
  }
  return true;
}

}  // namespace modurehab
