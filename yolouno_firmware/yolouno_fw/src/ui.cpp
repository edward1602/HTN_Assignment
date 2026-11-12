// LED, OLED va web cung doc MOT bo trang thai (slot_manager + gate_fsm).
//   FREE -> LED sang | OCCUPIED -> LED tat | UNKNOWN -> LED nhay cham
#include "ui.h"
#include "config.h"
#include "slot_manager.h"
#include "gate_fsm.h"
#include "uart_link.h"
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

static const uint8_t kLed[SLOT_COUNT] = {PIN_LED_P1, PIN_LED_P2, PIN_LED_P3};
static Adafruit_SSD1306 oled(128, 64, &Wire, -1);
static bool s_oledOk = false;

void ui_init() {
  for (int i = 0; i < SLOT_COUNT; i++) { pinMode(kLed[i], OUTPUT); digitalWrite(kLed[i], LOW); }
  Wire.begin(PIN_OLED_SDA, PIN_OLED_SCL);
  s_oledOk = oled.begin(SSD1306_SWITCHCAPVCC, OLED_ADDR);   // kiem tra dia chi/controller that cua OLED
  if (!s_oledOk) LOG("[ui] KHONG thay OLED @0x%02X\n", OLED_ADDR);
  else { oled.clearDisplay(); oled.display(); }
}

// Bo cuc 128x64:
//   y=0   : TRONG n/3 (chu to)
//   y=17  : P1: <trang thai>
//   y=26  : P2: <trang thai>
//   y=35  : P3: <trang thai>
//   y=46,55: toi da 2 thong bao theo muc uu tien (thuat toan giu nguyen)
static void drawOled() {
  GateInfo g; gate_getInfo(&g);
  char buf[32];
  oled.clearDisplay();
  oled.setTextColor(SSD1306_WHITE);

  // Dong 1: so cho trong
  oled.setTextSize(2); oled.setCursor(0, 0);
  snprintf(buf, sizeof(buf), "TRONG %d/%d", g.freeNow, SLOT_COUNT);
  oled.print(buf);

  // Dong 2-4: trang thai tung o P1, P2, P3 (FREE / OCCUPIED / UNKNOWN)
  oled.setTextSize(1);
  for (int i = 0; i < SLOT_COUNT; i++) {
    snprintf(buf, sizeof(buf), "P%d: %s", i + 1, slots_stateName(slots_state(i)));
    oled.setCursor(0, 20 + i * 11);
    oled.print(buf);
  }

  // Dong 5 (nho, duoi cung): canh bao quan trong nhat, neu khong co thi hien trang thai cong
  oled.setCursor(0, 54);
  if (g.inFault || g.outFault)      oled.print("! LOI CAM BIEN CONG");
  else if (!slots_sensorOnline())   oled.print("! MAT KET NOI SENSOR");
  else {
    snprintf(buf, sizeof(buf), "Cong: %s [%s]", gate_stateName(), g.autoMode ? "AUTO" : "TAY");
    oled.print(buf);
  }
  oled.display();
}

void ui_tick() {
  uint32_t now = millis();
  bool blink = (now / 500) % 2;
  for (int i = 0; i < SLOT_COUNT; i++) {
    SlotState s = slots_state(i);
    digitalWrite(kLed[i], s == SLOT_FREE ? HIGH : (s == SLOT_UNKNOWN ? blink : LOW));
  }
  static uint32_t tOled = 0;
  if (s_oledOk && now - tOled >= 250) { tOled = now; drawOled(); }
}
