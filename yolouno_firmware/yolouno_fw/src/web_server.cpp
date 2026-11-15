#include "web_server.h"
#include "config.h"
#include "web_page.h"
#include "status.h"
#include "gate_fsm.h"
#include "cmd_handler.h"
#include "control.h"
#include "mock_data.h"
#include <WiFi.h>
#include <ESPAsyncWebServer.h>

static AsyncWebServer s_server(80);

void net_begin() {
  // YoloUNO luon phat AP cho web local. STA ket noi cung hotspot voi Camera
  // de AP, STA va ESP-NOW tu dong dung chung mot kenh radio.
  // Khong bat auto-reconnect: qua trinh STA quet/ket noi lai co the lam SoftAP
  // doi kenh va ngat cac may dang mo web. Neu hotspot mat sau khi khoi dong,
  // SoftAP van giu kenh da dong bo; khoi dong lai YoloUNO de dong bo lai STA.
  WiFi.persistent(false);
  WiFi.mode(WIFI_AP_STA);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(false);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < WIFI_CONNECT_MS) delay(100);

  uint8_t apChannel = YOLO_AP_DEFAULT_CH;
  if (WiFi.status() == WL_CONNECTED) {
    apChannel = WiFi.channel();
    LOG("[net] STA %s kenh=%u\n", WiFi.localIP().toString().c_str(), apChannel);
  } else {
    // Dung cac lan thu lai ngam cua STA. Giu interface STA hoat dong vi Camera
    // dang gui ESP-NOW den MAC STA cua YoloUNO, nhung SoftAP dung kenh fallback.
    WiFi.disconnect(false, false);
    LOG("[net] canh bao: STA khong ket noi; ESP-NOW chi hoat dong neu Camera cung kenh %u\n",
        apChannel);
  }

  if (!WiFi.softAP(YOLO_AP_SSID, YOLO_AP_PASS, apChannel, false, 4)) {
    LOG("[net] khong khoi dong duoc AP local\n");
  } else {
    LOG("[net] AP %s IP=%s kenh=%u\n", YOLO_AP_SSID,
        WiFi.softAPIP().toString().c_str(), WiFi.channel());
  }
}

static uint32_t s_webSeq = 0;
static void sendJson(AsyncWebServerRequest* r, int code, const JsonDocument& d) {
  String s; serializeJson(d, s); r->send(code, "application/json", s);
}

void web_begin() {
  s_server.on("/", HTTP_GET, [](AsyncWebServerRequest* r) { r->send_P(200, "text/html; charset=utf-8", INDEX_HTML); });

  s_server.on("/api/status", HTTP_GET, [](AsyncWebServerRequest* r) {
    StaticJsonDocument<1536> d; status_fill(d.to<JsonObject>(), true); sendJson(r, 200, d);
  });

  // POST /api/gate?cmd=open|close[&force=1]
  // Lenh di qua control queue (cung bo xu ly voi UART/CoreIOT), cho ket qua toi da 1 s.
  s_server.on("/api/gate", HTTP_POST, [](AsyncWebServerRequest* r) {
    StaticJsonDocument<192> d;
    if (!r->hasParam("cmd")) { d["result"] = "BAD_COMMAND"; d["gate"] = gate_stateName(); sendJson(r, 400, d); return; }
    String cmd = r->getParam("cmd")->value();
    Command c{};
    snprintf(c.id, sizeof(c.id), "web-%lu-%lu", (unsigned long)millis(), (unsigned long)s_webSeq++);
    c.action = cmd == "open" ? ACT_OPEN : cmd == "close" ? ACT_CLOSE : ACT_INVALID;
    c.ttl_ms = 3000; c.rx_ms = millis(); c.src = SRC_WEB_LOCAL;
    c.force = r->hasParam("force") && r->getParam("force")->value() == "1";
    CmdResult res = CMD_ERROR; bool dup = false;
    bool ok = control_submitCommand(c, &res, &dup, 1000);
    d["result"] = ok ? cmd_resultName(res) : "TIMEOUT";
    d["gate"] = gate_stateName();
    sendJson(r, ok ? 200 : 503, d);
  });

  // POST /api/mode?m=auto|manual
  s_server.on("/api/mode", HTTP_POST, [](AsyncWebServerRequest* r) {
    StaticJsonDocument<128> d;
    if (r->hasParam("m")) gate_setAutoMode(r->getParam("m")->value() == "auto");
    d["result"] = "OK"; d["gate"] = gate_autoMode() ? "AUTO" : "MANUAL";
    sendJson(r, 200, d);
  });

#if ENABLE_MOCK
  // POST /api/mock/slots?s=0,1,2[&age=300]   0=FREE 1=OCCUPIED 2=UNKNOWN; age = tuoi mau (ms)
  s_server.on("/api/mock/slots", HTTP_POST, [](AsyncWebServerRequest* r) {
    StaticJsonDocument<96> d;
    uint8_t st[3] = {0, 0, 0};
    if (!r->hasParam("s") || sscanf(r->getParam("s")->value().c_str(), "%hhu,%hhu,%hhu", &st[0], &st[1], &st[2]) != 3) {
      d["result"] = "BAD_PARAM"; sendJson(r, 400, d); return;
    }
    uint32_t age = r->hasParam("age") ? (uint32_t)r->getParam("age")->value().toInt() : 300;
    mock_setSlots(st, age);
    d["result"] = "OK"; sendJson(r, 200, d);
  });
  // POST /api/mock/auto?on=1|0   (tat de test timeout 30 s -> UNKNOWN)
  s_server.on("/api/mock/auto", HTTP_POST, [](AsyncWebServerRequest* r) {
    StaticJsonDocument<96> d;
    mock_setAuto(r->hasParam("on") && r->getParam("on")->value() == "1");
    d["result"] = "OK"; d["auto"] = mock_autoOn(); sendJson(r, 200, d);
  });
  // POST /api/mock/plate?text=51A-12345&conf=0.9&slot=2   (slot 1..3 = P1..P3)
  s_server.on("/api/mock/plate", HTTP_POST, [](AsyncWebServerRequest* r) {
    StaticJsonDocument<96> d;
    String t = r->hasParam("text") ? r->getParam("text")->value() : String("51A-12345");
    float c = r->hasParam("conf") ? r->getParam("conf")->value().toFloat() : 0.9f;
    uint8_t sl = r->hasParam("slot") ? (uint8_t)r->getParam("slot")->value().toInt() : 0;
    mock_sendPlate(t.c_str(), c, sl);
    d["result"] = "OK"; sendJson(r, 200, d);
  });
#endif

  s_server.onNotFound([](AsyncWebServerRequest* r) { r->send(404, "text/plain", "Not found"); });
  s_server.begin();
}
