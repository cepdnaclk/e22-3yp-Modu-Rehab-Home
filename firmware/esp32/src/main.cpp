// ModuRehab motion-stream firmware.
//
// Reads up to four BMI160 IMUs (upper arm, forearm, hand, trunk), the optional joint encoders,
// the EMG voltage and the HX711 load cell, and prints one JSON line per sample
// at 50 Hz over USB serial for the simulator's sensor source:
//
//   {"t":123456,"imu":[[ax,ay,az,gx,gy,gz],null,null,null],"enc":[null,null],"emg_mv":212,"force_raw":-568101}
//
// Accelerations are in g, rotation rates in deg/s with the start-up gyro bias
// removed. Lines starting with '#' are status messages for people.
// Send 'b' over serial to repeat the gyro bias calibration (keep sensors still).
//
// LED: blue = keep still (calibrating), green = streaming, red = no IMU found.

#include <Arduino.h>
#include <HX711.h>
#include <Wire.h>
#include <esp32-hal-rgb-led.h>

#include "bmi160.h"
#include "board_config.h"

namespace {
namespace board = modurehab::board;

constexpr uint32_t kSamplePeriodUs = 20000;  // 50 Hz
constexpr size_t kImuCount = 4;  // upper arm, forearm, hand, trunk

modurehab::Bmi160 imus[kImuCount] = {
    modurehab::Bmi160(board::kImuUpperArmAddress),
    modurehab::Bmi160(board::kImuForearmAddress),
    modurehab::Bmi160(board::kImuHandAddress, Wire1),
    modurehab::Bmi160(board::kImuTrunkAddress, Wire1),
};
const char* const kImuNames[kImuCount] = {"upper arm", "forearm", "hand", "trunk"};

HX711 scale;
bool forceValid = false;
long forceRaw = 0;

volatile int32_t encoderCounts[2] = {0, 0};
constexpr int8_t kEncoderA[2] = {board::kElbowEncoderPinA, board::kWristEncoderPinA};
constexpr int8_t kEncoderB[2] = {board::kElbowEncoderPinB, board::kWristEncoderPinB};

uint32_t nextSampleUs = 0;

void setLed(uint8_t r, uint8_t g, uint8_t b) { rgbLedWrite(board::kRgbLedPin, r, g, b); }

// Counts both edges of channel A: direction comes from channel B.
void IRAM_ATTR onElbowEncoder() {
  encoderCounts[0] += (digitalRead(kEncoderA[0]) == digitalRead(kEncoderB[0])) ? -1 : 1;
}
void IRAM_ATTR onWristEncoder() {
  encoderCounts[1] += (digitalRead(kEncoderA[1]) == digitalRead(kEncoderB[1])) ? -1 : 1;
}

bool encoderFitted(size_t i) { return kEncoderA[i] >= 0 && kEncoderB[i] >= 0; }

void setupEncoders() {
  void (*handlers[2])() = {onElbowEncoder, onWristEncoder};
  for (size_t i = 0; i < 2; ++i) {
    if (!encoderFitted(i)) continue;
    pinMode(kEncoderA[i], INPUT_PULLUP);
    pinMode(kEncoderB[i], INPUT_PULLUP);
    attachInterrupt(digitalPinToInterrupt(kEncoderA[i]), handlers[i], CHANGE);
  }
}

size_t setupImus() {
  size_t found = 0;
  for (size_t i = 0; i < kImuCount; ++i) {
    if (i >= 2 && board::kI2c1SdaPin < 0) break;  // bus 1 disabled
    if (imus[i].begin()) {
      ++found;
      Serial.printf("# BMI160 %s at 0x%02X ready\n", kImuNames[i], imus[i].address());
    } else {
      Serial.printf("# BMI160 %s at 0x%02X not found\n", kImuNames[i], imus[i].address());
    }
  }
  return found;
}

void calibrateImus() {
  setLed(0, 0, 40);
  Serial.println("# Keep the sensors still: gyro calibration for 2 s");
  for (auto& imu : imus) {
    if (imu.ready() && !imu.calibrateGyro()) {
      Serial.printf("# Gyro calibration failed at 0x%02X\n", imu.address());
    }
  }
  Serial.println("# Gyro calibration done; streaming");
}

void printFloat3(const float v[3]) {
  Serial.printf("%.4f,%.4f,%.4f", v[0], v[1], v[2]);
}

void streamSample() {
  Serial.printf("{\"t\":%lu,\"imu\":[", static_cast<unsigned long>(millis()));
  for (size_t i = 0; i < kImuCount; ++i) {
    if (i) Serial.print(',');
    float accel[3], gyro[3];
    if (imus[i].ready() && imus[i].read(accel, gyro)) {
      Serial.print('[');
      printFloat3(accel);
      Serial.print(',');
      printFloat3(gyro);
      Serial.print(']');
    } else {
      Serial.print("null");
    }
  }
  Serial.print("],\"enc\":[");
  for (size_t i = 0; i < 2; ++i) {
    if (i) Serial.print(',');
    if (encoderFitted(i)) {
      noInterrupts();
      const int32_t counts = encoderCounts[i];
      interrupts();
      Serial.print(counts);
    } else {
      Serial.print("null");
    }
  }
  Serial.printf("],\"emg_mv\":%lu", static_cast<unsigned long>(analogReadMilliVolts(board::kEmgPin)));

  // HX711 converts at ~10 Hz: only read when a new value is ready (never block).
  if (scale.is_ready()) {
    forceRaw = scale.read();
    forceValid = true;
  }
  if (forceValid) {
    Serial.printf(",\"force_raw\":%ld}\n", forceRaw);
  } else {
    Serial.print(",\"force_raw\":null}\n");
  }
}
}  // namespace

void setup() {
  Serial.begin(115200);
  const unsigned long waitStart = millis();
  while (!Serial && millis() - waitStart < 3000) {
    delay(10);
  }
  setLed(0, 0, 0);
  Serial.println("# ModuRehab motion-stream firmware");

  if (!Wire.begin(board::kI2cSdaPin, board::kI2cSclPin, board::kI2cFrequencyHz)) {
    Serial.println("# I2C initialization failed");
  }
  if (board::kI2c1SdaPin >= 0 &&
      !Wire1.begin(board::kI2c1SdaPin, board::kI2c1SclPin, board::kI2cFrequencyHz)) {
    Serial.println("# I2C bus 1 initialization failed");
  }
  analogSetPinAttenuation(board::kEmgPin, ADC_11db);
  scale.begin(board::kHx711DataPin, board::kHx711ClockPin);
  setupEncoders();

  if (setupImus() == 0) {
    setLed(40, 0, 0);
    Serial.println("# No IMU found: streaming EMG/force only. Check SDA/SCL and power.");
  } else {
    calibrateImus();
  }
  setLed(0, 30, 0);
  nextSampleUs = micros();
}

void loop() {
  if (Serial.available()) {
    const int c = Serial.read();
    if (c == 'b') {
      calibrateImus();
      setLed(0, 30, 0);
      nextSampleUs = micros();
    }
  }
  if (static_cast<int32_t>(micros() - nextSampleUs) < 0) {
    return;
  }
  nextSampleUs += kSamplePeriodUs;
  if (static_cast<int32_t>(micros() - nextSampleUs) > static_cast<int32_t>(kSamplePeriodUs)) {
    nextSampleUs = micros();  // fell behind (e.g. serial blocked): skip, don't burst
  }
  streamSample();
}
