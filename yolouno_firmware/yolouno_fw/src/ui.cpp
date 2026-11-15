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

// OLED tu hoi phuc. Truoc day chi begin() 1 lan luc khoi dong nen:
//   - OLED khong tra loi luc boot (cap long, nguon len cham) -> toi vinh vien toi khi RST
//   - nguon sut (servo ghi/ket co khi) lam SSD1306 tu reset -> chip ve trang thai TAT man hinh,
//     firmware van ve buffer nhung man khong bao gio sang lai
// Nay moi OLED_CHECK_MS: hoi dia chi I2C; mat -> khoi dong lai bus; thay lai -> begin() lai;
// dang chay -> gui lai bo lenh cau hinh (KHONG co DISPLAYOFF nen khong nhap nhay) de danh thuc chip vua reset.
#define OLED_CHECK_MS 2000
static const uint8_t kOledWake[] = {
  0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40, 0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8,   // clock, mux, offset, bom sac, dia chi, lat
  0xDA, 0x12, 0x81, 0xCF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0x2E, 0xAF          // COM, contrast, precharge, VCOMH, man hinh BAT
};

static bool oledPresent() {
  Wire.beginTransmission(OLED_ADDR);
  return Wire.endTransmission() == 0;
}
static bool oledStart() {
  if (!oled.begin(SSD1306_SWITCHCAPVCC, OLED_ADDR, false, false)) return false;   // Wire da begin o ngoai
  oled.clearDisplay(); oled.display();
  return true;
}
static void oledHealth() {
  if (!oledPresent()) {
    if (s_oledOk) LOG("[ui] mat OLED @0x%02X, thu khoi dong lai I2C\n", OLED_ADDR);
    s_oledOk = false;
    Wire.end(); Wire.begin(PIN_OLED_SDA, PIN_OLED_SCL);    // go ket bus I2C sau khi sut nguon
    return;
  }
  if (!s_oledOk) {
    s_oledOk = oledStart();
    LOG("[ui] OLED %s\n", s_oledOk ? "da hoi phuc" : "van loi");
    return;
  }
  for (uint8_t c : kOledWake) oled.ssd1306_command(c);
}

void ui_init() {
  for (int i = 0; i < SLOT_COUNT; i++) { pinMode(kLed[i], OUTPUT); digitalWrite(kLed[i], LOW); }
  Wire.begin(PIN_OLED_SDA, PIN_OLED_SCL);
  s_oledOk = oledStart();                                 // kiem tra dia chi/controller that cua OLED
  if (!s_oledOk) LOG("[ui] KHONG thay OLED @0x%02X, se thu lai moi %d ms\n", OLED_ADDR, OLED_CHECK_MS);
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
  else if (g.denied)                oled.print("! HET CHO - KHONG MO");   // xe o F_IN nhung khong con cho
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
  static uint32_t tOled = 0, tCheck = 0;
  if (now - tCheck >= OLED_CHECK_MS) { tCheck = now; oledHealth(); }
  if (s_oledOk && now - tOled >= 250) { tOled = now; drawOled(); }
}
