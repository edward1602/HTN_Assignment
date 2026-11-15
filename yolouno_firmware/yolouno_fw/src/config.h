#pragma once
#include <Arduino.h>

// =====================================================================
//  CAU HINH TV2 - YoloUNO  (theo so do chan board Yolo UNO)
//  Nhan tren bo -> GPIO:  D2=5  D3=6  D4=7  D5=8  D6=9  D7=10  D8=17  D9=18
//                         SDA=11  SCL=12  | NeoPixel=45  BOOT=0  D13(LED onboard)=48
//  Cot GVS: D2=GPIO5, D13=GPIO48, D12=GPIO47, D11=GPIO38
//  Tranh: GPIO 0, 3, 45, 46 (strapping), 19, 20 (USB), 43, 44 (UART0/console).
// =====================================================================
#define PIN_LED_P1     6     // header D3  (anode qua dien tro 220-330 ohm; cathode -> GND)
#define PIN_LED_P2     7     // header D4
#define PIN_LED_P3     8     // header D5
#define PIN_SERVO      5     // cot GVS "D2" (G=nau, V=do, S=cam)
#define PIN_OLED_SDA   11    // cong I2C (do) hoac header SDA
#define PIN_OLED_SCL   12    // cong I2C (do) hoac header SCL
#define PIN_UART_TX    17    // header D8 -> RX cua module USB-UART (UART1, driver ESP-IDF)
#define PIN_UART_RX    18    // header D9 <- TX cua module USB-UART
#define PIN_F_IN       9     // header D6  : Flying Fish phia NGOAI barrier
#define PIN_F_OUT      10    // header D7  : Flying Fish phia TRONG barrier

#define OLED_ADDR      0x3C
#define FLYFISH_ACTIVE_LOW 1 // module Flying Fish thuong xuong LOW khi co vat can

// ---- Servo barrier (hieu chuan tren mo hinh that) ----
#define SERVO_CLOSED_DEG 135
#define SERVO_OPEN_DEG   45
#define SERVO_STEP_DEG   3     // moi buoc
#define SERVO_STEP_MS    15    // chu ky buoc -> quay muot, giam dong dinh

// ---- Thoi gian ----
#define SLOT_EXPIRE_MS      30000UL  // qua 30 s khong co snapshot hop le -> UNKNOWN
#define T_PARK_MS           10000UL  // xe vao -> den khi snapshot "nhin thay" xe da do (>= 1 chu ky + thoi gian do; DO THAT)
#define T_WAIT_MS           10000UL  // mo cong ma khong co xe qua -> dong lai
#define T_CLEAR_MS            800UL  // doi sau khi duoi xe qua F_OUT roi moi dong
#define T_EXIT_MS           15000UL  // xe ra: toi da cho
#define T_UNDER_MS          15000UL  // xe da qua F_IN, chua toi F_OUT (dang duoi barrier): cho toi da roi moi dong
#define PENDING_MAX_AGE_MS  60000UL  // chot an toan: pending khong ton tai qua lau
#define MAX_PENDING         6
#define SENSOR_DEBOUNCE_MS    50UL
#define SENSOR_STUCK_MS     30000UL  // bi chan lien tuc > 30 s -> bao loi cam bien

// ---- Che do cong ----
// 1 = TU DONG (phuong an A): F_IN thay xe + available>0 -> tu mo
// 0 = THU CONG kem interlock (phuong an B): chi mo khi co lenh, lenh bi tu choi neu het cho
#define GATE_AUTO_DEFAULT 1

// ---- Mang ----
// Bi mat dat trong src/secrets.h (da .gitignore). CI se dung gia tri mac dinh ben duoi de build duoc.
#if __has_include("secrets.h")
#include "secrets.h"
#endif
#ifndef WIFI_SSID
#define WIFI_SSID        "Nh1"
#endif
#ifndef WIFI_PASS
#define WIFI_PASS        "04050607@"
#endif
#ifndef OTA_PASSWORD
#define OTA_PASSWORD     "change-me"
#endif
#define OTA_HOSTNAME     "yolouno-parking"
#define WIFI_CONNECT_MS  15000UL
#define YOLO_AP_SSID       "YoloUNO-Parking"
#define YOLO_AP_PASS       "12345678"
#define YOLO_AP_DEFAULT_CH 6        // chi dung khi STA khong ket noi duoc hotspot

// ---- ESP-NOW ----
#define SENSOR_NODE_ID   1
#define ENFORCE_SENSOR_MAC 1        // chi nhan snapshot tu bo Camera da dang ky
#define SENSOR_MAC       {0x7C,0xE8,0xB1,0xAB,0x22,0xD8}
#define SNAPSHOT_PERIOD_MS 5000UL   // chu ky Sensor gui snapshot (TV1 xac nhan: 5 s)
#define SENSOR_OFFLINE_MS 15000UL   // ~3 chu ky khong co goi -> canh bao tren OLED/web

// ---- UART toi PC ----
#define UART_BAUD        115200
#define UART_LINE_MAX    512
#define HEARTBEAT_MS     2000UL
#define PC_TIMEOUT_MS    6000UL

// ---- Control task / hang doi ----
#define CONTROL_TICK_MS    10       // chu ky chay gate_fsm + servo trong control task
#define CONTROL_QUEUE_LEN  16

// ---- Mock data (chi de test khi chua co TV1/TV3). Bat bang env yolouno_mock hoac -DENABLE_MOCK=1 ----
#ifndef ENABLE_MOCK
#define ENABLE_MOCK 0
#endif

// ---- Log chan doan (kenh rieng, khong tron voi UART PC) ----
#ifndef PC_LINK_USB
#define PC_LINK_USB 1        // 1 = PC noi chuyen qua cap USB cua board, 0 = module USB-UART (GPIO17/18)
#endif
#if PC_LINK_USB
#define LOG(...) ((void)0)   // tat log de cap USB chi con dong JSON
#else
#define LOG(...) Serial.printf(__VA_ARGS__)
#endif
