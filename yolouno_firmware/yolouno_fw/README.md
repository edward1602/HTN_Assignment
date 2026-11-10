# Firmware YoloUNO (TV2) - Smart Parking

ESP32-S3 YoloUNO: nhan snapshot P1-P3 qua ESP-NOW, ACK, LED/OLED/servo, 2 cam bien F_IN/F_OUT,
webserver local, UART JSON voi PC. **Chua bien dich/nap tren phan cung** - chi `gate_fsm`,
`cmd_handler`, `slot_manager` da duoc kiem thu tren may tinh; cac file moi (control, preprocess, uart, mock)
chi moi kiem tra cu phap (xem muc Kiem thu).

## Kien truc (task / queue)
```
ESP-NOW: receive callback -> queue -> ESP-NOW task -> tien xu ly -+
UART:    ISR (driver ESP-IDF) -> event queue -> UART task -> tien xu ly +--> CONTROL QUEUE -> CONTROL TASK -> thiet bi
Web / mock ----------------------------------------------------+      (slots, gate_fsm, servo; cap nhat LED/OLED qua trang thai chung)
```
- Callback ESP-NOW chi day goi vao queue. Moi trang thai dung chung duoc bao ve bang mutex.
- **Tien xu ly** (`preprocess.*`): kiem tra hop le, chuan hoa du lieu truoc khi vao control queue.
- **So trung**: snapshot theo (node, boot, seq) trong `slot_manager`; lenh theo `command_id` trong `cmd_handler`.
- **Control task** (`control.*`) la noi DUY NHAT chay `gate_fsm` + servo va xu ly su kien theo thu tu nhan.
  Lenh tu web/UART gui vao control queue va cho ket qua (toi da 1 s).
- ACK ESP-NOW chi gui khi goi hop le VA vao duoc control queue (queue day -> khong ACK -> Sensor gui lai).

## Cau truc
```
src/
  config.h         GPIO, thoi gian, WiFi, che do cong  <- CHINH TRUOC TIEN
  types.h          payload ESP-NOW, kieu chung
  preprocess.*     tien xu ly: snapshot, command, plate
  control.*        control queue + control task (gate_fsm, servo, ket qua lenh)
  espnow_rx.*      nhan snapshot -> tien xu ly -> control queue -> ACK
  slot_manager.*   trang thai P1-P3, chong trung/cu, timeout 30 s -> UNKNOWN, o de xuat
  gate_sensors.*   F_IN/F_OUT: debounce + bao ket cam bien
  gate_fsm.*       barrier FSM + pending_entries + available (chong 2 xe sat nhau)
  cmd_handler.*    bo xu ly lenh DUNG CHUNG (web/UART): command_id, TTL, chong lap
  servo.*          servo quay muot, khong phat lenh luc khoi dong
  ui.*             LED + OLED
  uart_link.*      UART JSON voi PC (driver ESP-IDF: ngat -> event queue)
  mock_data.*      MOCK: bom snapshot/bien so gia (chi khi ENABLE_MOCK)
  ota.*            OTA qua mang, chi khi cong dong va khong co xe
  status.*         bo trang thai dung chung cho web + io_state
  web_server.*, web_page.h   web local
docs/INTERFACE_CONTRACT.md   hop dong giao dien voi TV1/TV3
test/host/         test logic tren may tinh (khong can phan cung)
tools/             fake_sensor.ino (thay TV1), fake_pc.py (thay TV3)
```

## Noi chan (theo so do chan Yolo UNO)
Moi GND cua thiet bi noi ve GND cua bo.

| Thiet bi | Noi vao bo | GPIO |
|---|---|---|
| OLED (VCC, GND, SDA, SCL) | cong I2C mau do, noi theo TEN chan | SDA 11 / SCL 12 |
| Servo SG90 | cot GVS "D2": nau->G, do->V, cam->S | 5 |
| LED P1 | anode (chan dai) -> dien tro 220-330 ohm -> header D3; cathode (chan ngan) -> GND | 6 |
| LED P2 | tuong tu, header D4 | 7 |
| LED P3 | tuong tu, header D5 | 8 |
| F_IN (Flying Fish) | VCC -> **3V3**, GND, OUT -> header D6 | 9 |
| F_OUT (Flying Fish) | VCC -> **3V3**, GND, OUT -> header D7 | 10 |
| UART toi PC (module USB-UART) | TX bo = header D8 -> RX module; RX bo = header D9 <- TX module; GND chung | 17 / 18 |

Servo: cap nguon 5V >= 2A qua USB-C, them tu 470-1000 uF song song nguon servo.

## Chay lan dau
1. Cai VS Code + extension PlatformIO. Mo thu muc `yolouno_fw`.
2. Sao chep `src/secrets.h.example` thanh `src/secrets.h`, dien WiFi 2,4 GHz that.
3. Cam USB-C, bam `Upload` (hoac `pio run -t upload`). Neu bao loi cong: giu BOOT, bam RST, tha RST roi tha BOOT, nap lai.
4. `pio device monitor` xem log. YoloUNO luon phat WiFi `YoloUNO-Parking`
   (mat khau `12345678`), web tai `http://192.168.4.1`. Dong STA cho biet IP tren
   hotspot va channel dung chung voi Camera/ESP-NOW.
5. Mo IP tren trinh duyet: thay 3 o, bam "Mo cong (ghi de het cho)" de thu servo.

Dat F_OUT sat phia trong barrier, F_IN sat phia ngoai. Giu UART0/USB cho log chan doan.

## Luat quan trong
- `available = max(0, free_snapshot - pending_entries)`; xe qua F_OUT -> `pending++` ngay;
  pending xoa khi snapshot co `t_cap >= t_entry + T_PARK_MS`.
- Moi lan mo chi 1 xe. Khong co du lieu hop le tu khi khoi dong -> khong tu mo.
- Xe ra khong cong cho; cho chi tang khi snapshot xac nhan o FREE.
- `OPEN` = cap 1 luot (tu dong sau T_WAIT_MS neu khong co xe), khong phai "giu mo".
- `force` chi nhan tu web local, khong nhan tu UART/CoreIOT.
- Gia dinh: F_IN dat ngoai vung quet cua can barrier. Khi dong, chi F_OUT chan moi mo lai chong ket.

## Giao thuc UART (JSON, 1 dong / ban tin, 115200 8N1) - DE XUAT, chot voi TV3
- TV2->PC: `hello`, `heartbeat`, `slots`, `io_state`, `command_result`
- PC->TV2: `hello`, `heartbeat`, `plate_result`, `command`
```
{"type":"slots","frame_id":{"node":1,"boot":123,"seq":45},"age_ms":820,"slots":["FREE","OCCUPIED","UNKNOWN"],"conf":[93,88,0],"free":1}
{"type":"io_state","io":{"gate":"CLOSED","servo":"CLOSED","mode":"AUTO","free":1,"pending":1,"available":0,"denied":false,"f_in":false,"f_out":false,...}}
{"type":"command","command_id":"a1b2","action":"OPEN","ttl_ms":5000}
{"type":"command_result","command_id":"a1b2","result":"REJECTED_FULL","duplicate":false,"gate":"CLOSED"}
{"type":"plate_result","plate":"51A-12345","conf":0.93,"readable":true,"frame_id":{"node":1,"boot":123,"seq":45}}
```
Ma ket qua: OK, ALREADY, REJECTED_FULL, REJECTED_NO_DATA, REJECTED_BLOCKED, EXPIRED, BAD_COMMAND.

## Payload ESP-NOW - xem `types.h`
Wire format da dong bo voi `sensor_camera_firmware/components/espnow_link/include/espnow_protocol.h`.
`ParkingNowSnapshot` dai 27 byte: magic, version, type, boot_id, frame_id, captured_ms,
period_ms, state[3] dang ky tu `E`/`F`, va logit_milli[3]. `ParkingNowAck` dai 12 byte:
magic, version, type, boot_id, frame_id. YoloUNO chuan hoa wire snapshot thanh `SnapshotMsg`
noi bo truoc khi dua vao control queue.

## Build
1. Copy `src/secrets.h.example` thanh `src/secrets.h` de cau hinh WiFi. Dat `SENSOR_MAC`
   trong `config.h` bang MAC STA cua Camera va bat `ENFORCE_SENSOR_MAC`. Chu ky Sensor la 5000 ms.
2. Hai env PlatformIO:
   - `yolouno`: ban chinh thuc (khong co mock).
   - `yolouno_mock`: ban TEST, web co bang "Gia lap" de bom snapshot/bien so khong can TV1/TV3.
   Nap ban test: `pio run -e yolouno_mock -t upload`.
3. `pio device monitor`. Ket noi AP `YoloUNO-Parking`, mo `http://192.168.4.1`.
4. Camera va STA cua YoloUNO ket noi cung hotspot de ESP-NOW tu dong cung channel.

## Kiem thu voi mock (khong can TV1/TV3)
Nap `yolouno_mock`, mo web, keo xuong bang **Gia lap (MOCK)**:
- Chon trang thai P1..P3 -> "Gui snapshot ngay" (tuoi mau mac dinh 300 ms). Mock tu gui lai moi 5 s neu bat "Tu dong gui".
- Tat "Tu dong gui" 30 s -> ca 3 o chuyen UNKNOWN (test timeout).
- Kich ban 2 xe sat nhau: dat con dung 1 o trong, che F_IN roi F_OUT (xe 1), che F_IN lan nua (xe 2) -> cong giu dong.
- "Gui bien so mau" -> bien so hien tren web/OLED.
Mock bom vao cung control queue (sau tien xu ly) nen di chung duong voi du lieu that, nhung KHONG qua ESP-NOW/UART.

## Kiem thu
- May tinh: `bash test/host/run.sh` (gate_fsm, cmd_handler, slot_manager).
- Phan cung: mock (tren), hoac `tools/fake_sensor` tren ESP32 thu hai de thu ESP-NOW that;
  `python tools/fake_pc.py <cong COM>` de thu UART.
- Thu cac muc ve nguon (servo + WiFi + web + OLED dong thoi khong reset), mat Sensor 30 s -> UNKNOWN,
  tat PC van mo/dong duoc tu web local.
