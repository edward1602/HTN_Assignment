#include "gate_sensors.h"
#include "config.h"

struct Din { uint8_t pin; bool stable, raw, fault; uint32_t tRaw, tBlocked; };
static Din s_in  {PIN_F_IN,  false, false, false, 0, 0};
static Din s_out {PIN_F_OUT, false, false, false, 0, 0};

static bool readBlocked(uint8_t pin) {
  int v = digitalRead(pin);
  return FLYFISH_ACTIVE_LOW ? (v == LOW) : (v == HIGH);
}
static void upd(Din& d, uint32_t now) {
  bool r = readBlocked(d.pin);
  if (r != d.raw) { d.raw = r; d.tRaw = now; }
  if (d.raw != d.stable && (uint32_t)(now - d.tRaw) >= SENSOR_DEBOUNCE_MS) {
    d.stable = d.raw;
    if (d.stable) d.tBlocked = now; else d.fault = false;
  }
  if (d.stable && !d.fault && (uint32_t)(now - d.tBlocked) > SENSOR_STUCK_MS) {
    d.fault = true;
    LOG("[gate] CANH BAO: cam bien chan %u bi ket > %lu ms\n", d.pin, (unsigned long)SENSOR_STUCK_MS);
  }
}
void gs_init() {
  pinMode(PIN_F_IN, INPUT);    // module Flying Fish co ngo ra chu dong; cap 3,3V
  pinMode(PIN_F_OUT, INPUT);
}
void gs_update() { uint32_t n = millis(); upd(s_in, n); upd(s_out, n); }
bool gs_inBlocked()  { return s_in.stable; }
bool gs_outBlocked() { return s_out.stable; }
bool gs_inFault()    { return s_in.fault; }
bool gs_outFault()   { return s_out.fault; }
