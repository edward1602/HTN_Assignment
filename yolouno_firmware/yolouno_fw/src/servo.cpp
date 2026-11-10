#include "servo.h"
#include "config.h"
#include <ESP32Servo.h>

static Servo s_sv;
static int s_cur = SERVO_CLOSED_DEG;   // gia dinh barrier dang dong luc khoi dong
static int s_target = SERVO_CLOSED_DEG;
static uint32_t s_last = 0;

void servo_init() {
  ESP32PWM::allocateTimer(0);
  s_sv.setPeriodHertz(50);
  s_sv.attach(PIN_SERVO, 500, 2400);
  s_sv.write(s_cur);                   // giu vi tri dong, khong phat lenh mo
}
void servo_open()  { s_target = SERVO_OPEN_DEG; }
void servo_close() { s_target = SERVO_CLOSED_DEG; }
void servo_tick() {
  uint32_t now = millis();
  if (s_cur == s_target || (uint32_t)(now - s_last) < SERVO_STEP_MS) return;
  s_last = now;
  int d = s_target - s_cur;
  int step = abs(d) < SERVO_STEP_DEG ? abs(d) : SERVO_STEP_DEG;
  s_cur += (d > 0) ? step : -step;
  s_sv.write(s_cur);
}
bool servo_atTarget()   { return s_cur == s_target; }
bool servo_targetOpen() { return s_target == SERVO_OPEN_DEG; }
bool servo_posClosed()  { return s_cur == SERVO_CLOSED_DEG; }
const char* servo_stateName() {
  if (s_cur != s_target) return "MOVING";
  return s_cur == SERVO_CLOSED_DEG ? "CLOSED" : "OPEN";
}
