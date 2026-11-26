#include <Arduino.h>
#include <HX711.h>

namespace {
constexpr uint8_t kDataPin = 4;
constexpr uint8_t kClockPin = 5;
HX711 scale;
}  // namespace

void setup() {
  Serial.begin(115200);
  scale.begin(kDataPin, kClockPin);
}

void loop() {
  if (scale.wait_ready_timeout(1000, 10)) {
    Serial.printf("HX711 raw counts: %ld\n", scale.read());
  } else {
    Serial.println("HX711 not ready. Check power, GND, DT and SCK.");
  }
  delay(1000);
}
