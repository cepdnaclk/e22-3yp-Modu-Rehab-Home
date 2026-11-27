#include <Arduino.h>

namespace {
constexpr uint8_t kSignalPin = 1;
constexpr uint32_t kSamples = 32;
}

void setup() {
  Serial.begin(115200);
  analogSetPinAttenuation(kSignalPin, ADC_11db);
}

void loop() {
  uint32_t totalMillivolts = 0;
  for (uint32_t sample = 0; sample < kSamples; ++sample) {
    totalMillivolts += analogReadMilliVolts(kSignalPin);
    delay(2);
  }
  Serial.printf("GPIO1 divider voltage: %lu mV\n",
                static_cast<unsigned long>((totalMillivolts + kSamples / 2) / kSamples));
  delay(1000);
}
