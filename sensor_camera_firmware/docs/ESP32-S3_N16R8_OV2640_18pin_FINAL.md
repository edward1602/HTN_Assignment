# Hướng dẫn cấu hình OV2640 breakout đỏ 18 chân với ESP32-S3 N16R8

> Mục tiêu: dùng **module OV2640 2 MP breakout đỏ 18 chân** như ảnh thực tế, với **ESP32-S3 N16R8** (16 MB Flash + 8 MB PSRAM) và **ESP-IDF** thông qua driver `esp32-camera`. Tài liệu này bám theo silkscreen thật của module: bus dữ liệu được ghi **D0...D7**.

---

## 1. Kiến trúc giao tiếp

OV2640 không truyền ảnh qua I2C.

Nó sử dụng hai nhóm giao tiếp:

```text
                    ESP32-S3
                       │
        ┌──────────────┴──────────────┐
        │                             │
     SCCB                         DVP 8-bit
  (gần giống I2C)              truyền dữ liệu ảnh
        │                             │
   SIOC + SIOD             D0...D7, PCLK,
        │                   VSYNC, HREF
        └──────────────┬──────────────┘
                       │
                    OV2640
```

- `SIOC`, `SIOD`: dùng để ghi/đọc thanh ghi cấu hình OV2640.
- `D0...D7`: bus dữ liệu ảnh song song 8 bit.
- `PCLK`: pixel clock do camera xuất ra.
- `VSYNC`: đồng bộ frame.
- `HREF`: báo vùng dữ liệu hợp lệ của từng dòng ảnh.
- `XCLK`: clock do ESP32-S3 cấp cho OV2640.
- `RESET`: reset camera.
- `PWDN`: power-down camera.

---

# 2. Pinout chính xác của module OV2640 breakout đỏ 18 chân

Pinout dưới đây được chốt theo đúng sơ đồ chân của module mà người dùng cung cấp:

| Pin | Tín hiệu | Chức năng |
|---:|---|---|
| 1 | GND | Ground |
| 2 | VCC | Nguồn 3.3 V |
| 3 | SCL | SCCB serial clock |
| 4 | VSYNC | Frame valid / đồng bộ frame |
| 5 | SDA / SIO | SCCB serial data |
| 6 | HREF | Data valid / đồng bộ dòng |
| 7 | D0 | Data output bit 0 |
| 8 | RESET | Reset sensor |
| 9 | D2 | Data output bit 2 |
| 10 | D1 | Data output bit 1 |
| 11 | D4 | Data output bit 4 |
| 12 | D3 | Data output bit 3 |
| 13 | D6 | Data output bit 6 |
| 14 | D5 | Data output bit 5 |
| 15 | DCLK | Data clock / Pixel Clock |
| 16 | D7 | Data output bit 7 |
| 17 | PWDN | Power Down |
| 18 | NC | Không sử dụng |

## Điểm cần nhớ

Module này **không đưa XCLK ra header**.

Do đó:

- `DCLK` trên module chính là tín hiệu mà driver `esp32-camera` gọi là `PCLK`.
- Không nối GPIO ESP32-S3 nào vào `XCLK`.
- Không cấu hình GPIO vật lý cho XCLK từ header module này.
- Bus dữ liệu ngoài PCB là `D0...D7`, nên ánh xạ thẳng vào `pin_d0...pin_d7`.

> Khi đi dây, hãy bám theo **tên tín hiệu** chứ không chỉ nhìn số pin, vì thứ tự các chân data bị đan xen: ví dụ pin 9 là D2 nhưng pin 10 là D1.

# 3. Ánh xạ bus dữ liệu vào `esp32-camera`

Với module đỏ này:

| OV2640 board | `esp32-camera` |
|---|---|
| D0 | `pin_d0` |
| D1 | `pin_d1` |
| D2 | `pin_d2` |
| D3 | `pin_d3` |
| D4 | `pin_d4` |
| D5 | `pin_d5` |
| D6 | `pin_d6` |
| D7 | `pin_d7` |

Tức là **không dịch bit**.

```c
.pin_d0 = CAM_PIN_D0,
.pin_d1 = CAM_PIN_D1,
.pin_d2 = CAM_PIN_D2,
.pin_d3 = CAM_PIN_D3,
.pin_d4 = CAM_PIN_D4,
.pin_d5 = CAM_PIN_D5,
.pin_d6 = CAM_PIN_D6,
.pin_d7 = CAM_PIN_D7,
```

# 4. Sơ đồ GPIO đã chốt cho board ESP32-S3 N16R8

Mapping dưới đây được chốt cho board ESP32-S3 N16R8 trong pinout đã cung cấp.

| OV2640 | Pin vật lý | ESP32-S3 GPIO | `esp32-camera` |
|---|---:|---:|---|
| D0 | 7 | GPIO4 | `pin_d0` |
| D1 | 10 | GPIO5 | `pin_d1` |
| D2 | 9 | GPIO6 | `pin_d2` |
| D3 | 12 | GPIO7 | `pin_d3` |
| D4 | 11 | GPIO8 | `pin_d4` |
| D5 | 14 | GPIO9 | `pin_d5` |
| D6 | 13 | GPIO10 | `pin_d6` |
| D7 | 16 | GPIO11 | `pin_d7` |
| DCLK | 15 | GPIO13 | `pin_pclk` |
| VSYNC | 4 | GPIO14 | `pin_vsync` |
| HREF | 6 | GPIO15 | `pin_href` |
| SDA / SIO | 5 | GPIO16 | `pin_sccb_sda` |
| SCL | 3 | GPIO17 | `pin_sccb_scl` |
| PWDN | 17 | GPIO18 | `pin_pwdn` |
| RESET | 8 | GPIO12 | `pin_reset` |
| VCC | 2 | 3V3 | nguồn |
| GND | 1 | GND | ground |
| NC | 18 | Không nối | - |

### Sơ đồ đi dây

```text
OV2640 breakout đỏ                ESP32-S3 N16R8
────────────────────────────────────────────────

Pin 1   GND      ──────────────── GND
Pin 2   VCC      ──────────────── 3V3

Pin 7   D0       ──────────────── GPIO4
Pin 10  D1       ──────────────── GPIO5
Pin 9   D2       ──────────────── GPIO6
Pin 12  D3       ──────────────── GPIO7
Pin 11  D4       ──────────────── GPIO8
Pin 14  D5       ──────────────── GPIO9
Pin 13  D6       ──────────────── GPIO10
Pin 16  D7       ──────────────── GPIO11

Pin 15  DCLK     ───────────────► GPIO13
Pin 4   VSYNC    ───────────────► GPIO14
Pin 6   HREF     ───────────────► GPIO15

Pin 5   SDA/SIO  ◄──────────────► GPIO16
Pin 3   SCL      ◄─────────────── GPIO17

Pin 17  PWDN     ◄─────────────── GPIO18
Pin 8   RESET    ◄─────────────── GPIO12

Pin 18  NC       ──────────────── Không nối
```

## Không có chân XCLK trên header module này

Đây là khác biệt quan trọng so với nhiều module OV2640 khác.

Không dùng:

```text
XCLK -> GPIO12
```

GPIO12 không dùng làm XCLK; trong cấu hình của project, chân này được dùng để điều khiển RESET của camera.

### Các GPIO nên tránh trên board này

| GPIO | Lý do nên tránh |
|---:|---|
| GPIO0 | BOOT / strapping |
| GPIO19 | USB D- |
| GPIO20 | USB D+ |
| GPIO43 | UART0 TX, nên giữ cho debug |
| GPIO44 | UART0 RX, nên giữ cho debug |
| GPIO45 | Strapping / boot-related |
| GPIO46 | Strapping / boot-related |
| GPIO47 | RGB LED onboard theo pinout board |

Các GPIO `GPIO9...GPIO14` có thể có chức năng phụ `FSPI...` trên pinout board. Đây chỉ là alternate function, không có nghĩa chúng bị chiếm cố định.

# 5. Lưu ý về nguồn

Module này sử dụng:

```text
3.3 V
```

Không nối chân `3.3V` của module trực tiếp vào 5 V.

Nếu ESP32-S3 được cấp nguồn bằng USB Type-C:

```text
USB Type-C 5 V
       │
       ▼
ESP32-S3 board
       │
  regulator 3.3 V
       │
       ├──────── ESP32-S3
       │
       └──────── OV2640 3.3 V
```

Trong giai đoạn thử nghiệm, nên cấp OV2640 từ chân `3V3` của board ESP32-S3.

Phải nối chung:

```text
GND ESP32-S3 ─── GND OV2640
```

---

# 6. Cài driver `esp32-camera`

Trong project ESP-IDF:

```bash
idf.py add-dependency "espressif/esp32-camera"
```

Sau đó build:

```bash
idf.py build
```

Driver chính thức:

```text
https://github.com/espressif/esp32-camera
```

---

# 7. File `camera_pins.h`

Tạo file:

```text
main/camera_pins.h
```

Nội dung:

```c
#pragma once

#define CAM_PIN_D0       4
#define CAM_PIN_D1       5
#define CAM_PIN_D2       6
#define CAM_PIN_D3       7
#define CAM_PIN_D4       8
#define CAM_PIN_D5       9
#define CAM_PIN_D6       10
#define CAM_PIN_D7       11

#define CAM_PIN_PCLK     13
#define CAM_PIN_VSYNC    14
#define CAM_PIN_HREF     15

#define CAM_PIN_SIOD     16
#define CAM_PIN_SIOC     17

#define CAM_PIN_PWDN     18
#define CAM_PIN_RESET    12
```

> Không định nghĩa `CAM_PIN_XCLK` vì module này không đưa XCLK ra header.

# 8. Cấu hình `camera_config_t`

File:

```text
main/main.c
```

Ví dụ tối thiểu:

```c
#include <stdio.h>

#include "esp_log.h"
#include "esp_err.h"
#include "esp_camera.h"

#include "camera_pins.h"

static const char *TAG = "OV2640";

static esp_err_t camera_init(void)
{
    camera_config_t config = {
        .pin_pwdn = CAM_PIN_PWDN,
        .pin_reset = CAM_PIN_RESET,

        .pin_sccb_sda = CAM_PIN_SIOD,
        .pin_sccb_scl = CAM_PIN_SIOC,

        .pin_d0 = CAM_PIN_D0,
        .pin_d1 = CAM_PIN_D1,
        .pin_d2 = CAM_PIN_D2,
        .pin_d3 = CAM_PIN_D3,
        .pin_d4 = CAM_PIN_D4,
        .pin_d5 = CAM_PIN_D5,
        .pin_d6 = CAM_PIN_D6,
        .pin_d7 = CAM_PIN_D7,

        .pin_vsync = CAM_PIN_VSYNC,
        .pin_href  = CAM_PIN_HREF,
        .pin_pclk  = CAM_PIN_PCLK,

        .pixel_format = PIXFORMAT_JPEG,

        .frame_size = FRAMESIZE_QVGA,

        .jpeg_quality = 12,

        .fb_count = 1,

        .fb_location = CAMERA_FB_IN_PSRAM,

        .grab_mode = CAMERA_GRAB_WHEN_EMPTY
    };

    esp_err_t err = esp_camera_init(&config);

    if (err != ESP_OK)
    {
        ESP_LOGE(TAG,
                 "Camera init failed: 0x%x",
                 err);

        return err;
    }

    ESP_LOGI(TAG, "OV2640 initialized");

    return ESP_OK;
}
```

---

# 9. Chụp thử một frame

Sau khi camera init thành công:

```c
static void camera_test_capture(void)
{
    camera_fb_t *fb = esp_camera_fb_get();

    if (fb == NULL)
    {
        ESP_LOGE(TAG, "Failed to capture frame");
        return;
    }

    ESP_LOGI(
        TAG,
        "Frame captured: %ux%u, %u bytes",
        (unsigned)fb->width,
        (unsigned)fb->height,
        (unsigned)fb->len
    );

    esp_camera_fb_return(fb);
}
```

`app_main()`:

```c
void app_main(void)
{
    if (camera_init() != ESP_OK)
    {
        ESP_LOGE(TAG, "Camera startup failed");
        return;
    }

    while (1)
    {
        camera_test_capture();

        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}
```

Nhớ thêm:

```c
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
```

---

# 10. Cấu hình ban đầu nên dùng

Khi bring-up phần cứng lần đầu, không nên chạy ngay UXGA.

Khuyến nghị:

```c
.pixel_format = PIXFORMAT_JPEG;
.frame_size   = FRAMESIZE_QVGA;
.jpeg_quality = 12;
.fb_count     = 1;
```

Trong đó:

```text
QVGA = 320 × 240
```

Lý do:

- dễ kiểm tra wiring;
- cần ít RAM hơn;
- tốc độ frame tốt hơn;
- dễ debug;
- JPEG giảm lượng dữ liệu phải lưu trong framebuffer.

Sau khi hệ thống chạy ổn mới thử:

```text
VGA   = 640 × 480
SVGA  = 800 × 600
XGA   = 1024 × 768
SXGA  = 1280 × 1024
UXGA  = 1600 × 1200
```

---

# 11. Clock của module này

Module đỏ này **không đưa chân XCLK ra header**.

Tín hiệu clock mà ESP32-S3 nhận trực tiếp từ module là:

```text
DCLK = Pixel Clock = PCLK
```

Do đó trong `camera_config_t` ta chỉ cần:

```c
.pin_pclk = CAM_PIN_PCLK,
```

Không cấu hình:

```c
.pin_xclk
.xclk_freq_hz
.ledc_timer
.ledc_channel
```

cho kết nối header của module này.

Nếu sau này dùng một biến thể OV2640 khác có chân XCLK ngoài header thì phải cấu hình lại theo đúng module đó.

# 12. SCCB là gì?

OV2640 sử dụng **SCCB - Serial Camera Control Bus**.

Về cách sử dụng nó gần giống I2C:

```text
ESP32-S3             OV2640
────────             ──────

GPIO17 SIOC ───────► SIOC

GPIO16 SIOD ◄──────► SIOD
```

SCCB chỉ dùng để:

- xác định camera;
- ghi thanh ghi;
- chọn resolution;
- chọn JPEG/RGB/YUV;
- cấu hình gain;
- exposure;
- white balance;
- orientation;
- các tham số sensor khác.

**Ảnh không truyền qua SCCB.**

---

# 13. Luồng dữ liệu ảnh

Sau khi sensor được cấu hình:

```text
                   ┌───────────────┐
                   │    OV2640     │
                   └───────┬───────┘
                           │
                         VSYNC
                           │
                     bắt đầu frame
                           │
                           ▼
                  ┌─────────────────┐
                  │ từng dòng ảnh   │
                  └────────┬────────┘
                           │
                          HREF
                           │
                           ▼
                 D0...D7 + PCLK
                           │
                           ▼
                ┌──────────────────┐
                │ ESP32-S3 LCD_CAM │
                │       + DMA      │
                └────────┬─────────┘
                         │
                         ▼
                    Frame Buffer
                         │
                         ▼
                   application
```

Ứng dụng lấy frame bằng:

```c
camera_fb_t *fb = esp_camera_fb_get();
```

Sau khi xử lý xong phải trả buffer:

```c
esp_camera_fb_return(fb);
```

Không được quên bước này.

---

# 14. Ý nghĩa `camera_fb_t`

Một frame nhận được có dạng:

```c
camera_fb_t *fb;
```

Các trường quan trọng:

```c
fb->buf
fb->len
fb->width
fb->height
fb->format
```

Ví dụ:

```text
fb->buf
   ↓
con trỏ tới dữ liệu JPEG

fb->len
   ↓
kích thước JPEG tính bằng byte

fb->width
   ↓
320

fb->height
   ↓
240
```

Nếu dùng:

```c
PIXFORMAT_JPEG
```

thì:

```text
fb->buf = dữ liệu file JPEG đã nén
```

Có thể:

- gửi qua Wi-Fi;
- gửi HTTP;
- lưu SD card;
- truyền về ESP32 trung tâm;
- gửi về Raspberry Pi;
- hiển thị trên web dashboard.

---

# 15. PSRAM trên ESP32-S3 N16R8

Board đang dùng là **ESP32-S3 N16R8**, tức cấu hình bộ nhớ mục tiêu là:

```text
Flash  = 16 MB
PSRAM  = 8 MB
```

Với camera, nên dùng PSRAM để chứa framebuffer vì dung lượng ảnh có thể khá lớn.

Trong:

```bash
idf.py menuconfig
```

kiểm tra PSRAM đã được bật cho đúng module ESP32-S3 đang dùng.

Sau đó dùng mặc định:

```c
.fb_location = CAMERA_FB_IN_PSRAM;
```

Với board N16R8 này, đây là cấu hình nên ưu tiên.

Nếu board không có PSRAM hoặc PSRAM chưa hoạt động, để bring-up ở độ phân giải thấp có thể thử:

```c
.fb_location = CAMERA_FB_IN_DRAM;
```

và:

```c
.frame_size = FRAMESIZE_QQVGA;
```

hoặc:

```c
.frame_size = FRAMESIZE_QVGA;
```

---

# 16. Kiểm tra PSRAM bằng code

Có thể test trước khi init camera:

```c
#include "esp_psram.h"

if (esp_psram_is_initialized())
{
    ESP_LOGI(TAG, "PSRAM initialized");
}
else
{
    ESP_LOGW(TAG, "PSRAM NOT initialized");
}
```

---

# 17. Cấu trúc project đề xuất

```text
ov2640_test/
│
├── CMakeLists.txt
│
├── sdkconfig
│
└── main/
    │
    ├── CMakeLists.txt
    ├── main.c
    ├── camera.c
    ├── camera.h
    └── camera_pins.h
```

Nên tách phần camera:

```text
camera.c
camera.h
```

khỏi `main.c`.

---

# 18. `camera.h`

```c
#pragma once

#include "esp_err.h"
#include "esp_camera.h"

esp_err_t camera_init(void);

camera_fb_t *camera_capture(void);

void camera_release(camera_fb_t *fb);
```

---

# 19. `camera.c`

```c
#include "camera.h"
#include "camera_pins.h"

#include "esp_log.h"

static const char *TAG = "camera";

esp_err_t camera_init(void)
{
    camera_config_t config = {
        .pin_pwdn = CAM_PIN_PWDN,
        .pin_reset = CAM_PIN_RESET,

        .pin_sccb_sda = CAM_PIN_SIOD,
        .pin_sccb_scl = CAM_PIN_SIOC,

        .pin_d0 = CAM_PIN_D0,
        .pin_d1 = CAM_PIN_D1,
        .pin_d2 = CAM_PIN_D2,
        .pin_d3 = CAM_PIN_D3,
        .pin_d4 = CAM_PIN_D4,
        .pin_d5 = CAM_PIN_D5,
        .pin_d6 = CAM_PIN_D6,
        .pin_d7 = CAM_PIN_D7,

        .pin_vsync = CAM_PIN_VSYNC,
        .pin_href = CAM_PIN_HREF,
        .pin_pclk = CAM_PIN_PCLK,

        .pixel_format = PIXFORMAT_JPEG,
        .frame_size = FRAMESIZE_QVGA,

        .jpeg_quality = 12,

        .fb_count = 1,

        .fb_location = CAMERA_FB_IN_PSRAM,

        .grab_mode = CAMERA_GRAB_WHEN_EMPTY
    };

    esp_err_t err = esp_camera_init(&config);

    if (err != ESP_OK)
    {
        ESP_LOGE(
            TAG,
            "esp_camera_init failed: 0x%x",
            err
        );

        return err;
    }

    ESP_LOGI(TAG, "Camera initialized");

    return ESP_OK;
}

camera_fb_t *camera_capture(void)
{
    camera_fb_t *fb = esp_camera_fb_get();

    if (fb == NULL)
    {
        ESP_LOGE(TAG, "Capture failed");
        return NULL;
    }

    return fb;
}

void camera_release(camera_fb_t *fb)
{
    if (fb != NULL)
    {
        esp_camera_fb_return(fb);
    }
}
```

---

# 20. `main.c` tối giản

```c
#include <stdio.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "esp_log.h"

#include "camera.h"

static const char *TAG = "main";

void app_main(void)
{
    if (camera_init() != ESP_OK)
    {
        ESP_LOGE(TAG, "Camera initialization failed");
        return;
    }

    while (1)
    {
        camera_fb_t *fb = camera_capture();

        if (fb != NULL)
        {
            ESP_LOGI(
                TAG,
                "Image: %ux%u | %u bytes",
                (unsigned)fb->width,
                (unsigned)fb->height,
                (unsigned)fb->len
            );

            /*
             * Xử lý ảnh tại đây:
             *
             * - gửi Wi-Fi
             * - HTTP server
             * - lưu SD
             * - AI inference
             * - gửi về ESP32 trung tâm
             */

            camera_release(fb);
        }

        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}
```

---

# 21. `main/CMakeLists.txt`

```cmake
idf_component_register(
    SRCS
        "main.c"
        "camera.c"

    INCLUDE_DIRS
        "."
)
```

Dependency `esp32-camera` được Component Manager lấy từ `idf_component.yml`.

---

# 22. Trình tự bring-up phần cứng

Không nên viết web dashboard ngay từ đầu.

Nên test theo thứ tự:

```text
Bước 1
│
├── kiểm tra 3.3 V
│
▼
Bước 2
│
├── camera được SCCB detect
│
▼
Bước 3
│
├── esp_camera_init() == ESP_OK
│
▼
Bước 4
│
├── esp_camera_fb_get() != NULL
│
▼
Bước 5
│
├── kiểm tra width / height / len
│
▼
Bước 6
│
├── chụp liên tục
│
▼
Bước 7
│
├── HTTP / Wi-Fi streaming
│
▼
Bước 8
│
└── thuật toán xử lý ảnh / AI
```

---

# 23. Debug bằng oscilloscope / logic analyzer

Nếu camera không hoạt động, ưu tiên kiểm tra:

### DCLK / PCLK

Sau khi camera hoạt động, chân:

```text
DCLK
```

phải có clock khi sensor xuất dữ liệu.

### SCCB

Khi `esp_camera_init()` chạy phải thấy hoạt động trên:

```text
SIOC
SIOD
```

### PCLK

Sau khi camera được cấu hình, chân:

```text
PCLK
```

phải có clock khi camera xuất dữ liệu.

### VSYNC

Phải có xung định kỳ tương ứng với frame.

---

# 24. Các lỗi thường gặp

## Lỗi 1 - camera không detect

Ví dụ:

```text
Camera probe failed
```

Kiểm tra:

```text
3.3V
GND
SIOC
SIOD
DCLK
RESET
PWDN
```

Ưu tiên kiểm tra SCCB và XCLK trước.

---

## Lỗi 2 - init thành công nhưng không lấy được frame

Kiểm tra:

```text
D0...D7
PCLK
VSYNC
HREF
```

Đặc biệt kiểm tra mapping:

```text
OV2640 board D0 → ESP driver pin_d0
...
OV2640 board D7 → ESP driver pin_d7
```

---

## Lỗi 3 - ảnh hỏng / sọc / dữ liệu sai

Nguyên nhân thường gặp:

- bus D0...D7 nối sai thứ tự;
- dây breadboard quá dài;
- GND kém;
- DCLK/PCLK không ổn định;
- nguồn 3.3 V nhiễu;
- PCLK/HREF/VSYNC nối sai;
- jumper lỏng.

Camera truyền bus song song tốc độ cao nên dây nên ngắn.

Khuyến nghị:

```text
camera ↔ ESP32-S3
```

càng gần nhau càng tốt.

---

# 25. PWDN và RESET

Nếu điều khiển bằng GPIO:

```c
.pin_pwdn = CAM_PIN_PWDN;
.pin_reset = CAM_PIN_RESET;
```

Driver sẽ điều khiển các tín hiệu cần thiết khi init.

Không nên tự đoán mức logic và buộc cố định hai chân này trong lần thử đầu nếu chưa kiểm tra schematic module.

---

# 26. JPEG hay RGB565?

## JPEG

```c
.pixel_format = PIXFORMAT_JPEG;
```

Ưu điểm:

- dữ liệu nhỏ;
- phù hợp streaming;
- phù hợp Wi-Fi;
- ít tốn framebuffer hơn;
- OV2640 có JPEG encoder.

Dùng khi:

```text
camera
 → JPEG
 → Wi-Fi
 → web dashboard
```

---

## RGB565

```c
.pixel_format = PIXFORMAT_RGB565;
```

Phù hợp nếu cần xử lý trực tiếp pixel màu.

Nhưng:

```text
320 × 240 × 2 byte
= 153600 byte/frame
```

Trong khi JPEG thường nhỏ hơn nhiều.

---

## Grayscale

```c
.pixel_format = PIXFORMAT_GRAYSCALE;
```

Có thể phù hợp cho một số thuật toán thị giác nhúng vì giảm dữ liệu.

Tuy nhiên cần kiểm tra pipeline cụ thể của model/thuật toán.

---

# 27. Cấu hình phù hợp cho project bãi đỗ xe

Giai đoạn đầu:

```text
OV2640
   │
   ▼
QVGA 320×240
   │
   ▼
ESP32-S3 camera node
   │
   ├── capture
   ├── tiền xử lý
   └── JPEG / ROI
         │
         ▼
      Wi-Fi
         │
         ▼
ESP32-S3 trung tâm / server
```

Đừng bắt đầu với UXGA.

Đầu tiên hãy chứng minh:

```text
camera hoạt động
      ↓
frame ổn định
      ↓
ảnh đúng
      ↓
streaming ổn
      ↓
sau đó mới làm thuật toán
```

---

# 28. Checklist trước khi cấp nguồn

- [ ] Xác nhận module đúng loại OV2640 breakout 18 chân.
- [ ] Đối chiếu tên chân in trên PCB.
- [ ] Chân 17 thực sự là `3.3V`.
- [ ] Chân 18 thực sự là `GND`.
- [ ] Không cấp 5 V trực tiếp vào chân 3.3 V camera.
- [ ] GND camera và ESP32-S3 nối chung.
- [ ] D0 → `pin_d0`.
- [ ] D7 → `pin_d7`.
- [ ] SIOC và SIOD không bị đảo.
- [ ] PCLK và XCLK không bị đảo.
- [ ] VSYNC và HREF không bị đảo.
- [ ] PSRAM được bật nếu dùng framebuffer trong PSRAM.
- [ ] Bắt đầu với QVGA + JPEG.

---

# 29. Checklist phần mềm

- [ ] ESP-IDF project build được.
- [ ] dependency `espressif/esp32-camera` được thêm.
- [ ] `camera_pins.h` đúng wiring thực tế.
- [ ] `esp_camera_init()` trả `ESP_OK`.
- [ ] `esp_camera_fb_get()` trả khác `NULL`.
- [ ] `fb->len > 0`.
- [ ] `fb->width == 320`.
- [ ] `fb->height == 240`.
- [ ] luôn gọi `esp_camera_fb_return()` sau khi xử lý frame.

---

# 30. Prompt đưa cho AI để hiện thực project

Có thể copy nguyên prompt sau:

```text
Tôi đang dùng board ESP32-S3 N16R8 với ESP-IDF và module OV2640 2 MP breakout đỏ 18 chân.

Thông tin board:
- ESP32-S3
- Flash 16 MB
- PSRAM 8 MB
- Dùng ESP-IDF thuần
- Dùng component espressif/esp32-camera

Pinout chính xác của module OV2640:

Pin 1  GND
Pin 2  VCC 3.3V
Pin 3  SCL
Pin 4  VSYNC
Pin 5  SDA/SIO
Pin 6  HREF
Pin 7  D0
Pin 8  RESET
Pin 9  D2
Pin 10 D1
Pin 11 D4
Pin 12 D3
Pin 13 D6
Pin 14 D5
Pin 15 DCLK
Pin 16 D7
Pin 17 PWDN
Pin 18 NC

LƯU Ý:
- Module này không đưa XCLK ra header.
- DCLK chính là PCLK trong esp32-camera.
- Không cấu hình pin_xclk/xclk_freq_hz/LEDC cho header module này.
- Bus data D0...D7 ánh xạ thẳng vào pin_d0...pin_d7.

Wiring đã chốt:

D0    -> GPIO4
D1    -> GPIO5
D2    -> GPIO6
D3    -> GPIO7
D4    -> GPIO8
D5    -> GPIO9
D6    -> GPIO10
D7    -> GPIO11

DCLK  -> GPIO13
VSYNC -> GPIO14
HREF  -> GPIO15

SDA/SIO -> GPIO16
SCL     -> GPIO17

PWDN  -> GPIO18
RESET -> GPIO12

VCC -> 3V3
GND -> GND
NC  -> không nối

Yêu cầu:
1. Tách camera.c, camera.h, camera_pins.h.
2. Dùng ESP-IDF thuần.
3. Dùng espressif/esp32-camera.
4. PIXFORMAT_JPEG.
5. Bắt đầu FRAMESIZE_QVGA 320x240.
6. jpeg_quality = 12.
7. fb_count = 1.
8. framebuffer trong PSRAM.
9. Kiểm tra lỗi esp_camera_init().
10. camera_capture() trả camera_fb_t *.
11. camera_release() trả framebuffer.
12. app_main() chụp 1 frame mỗi giây và in width, height, len.
13. Chưa thêm Wi-Fi/web server.
14. Không tự đổi GPIO D0...D7.
15. Không thêm XCLK vào GPIO12; GPIO12 đang được dùng cho RESET của camera.
16. DCLK của module phải nối vào pin_pclk.
17. Tránh GPIO19/20 vì USB D-/D+.
18. Giữ GPIO43/44 cho UART debug.
19. Tránh GPIO0, GPIO45, GPIO46 vì boot/strapping.
20. Tránh GPIO47 vì RGB LED onboard.
```

# 31. Các thông số không nên tự ý thay ở lần chạy đầu

Giữ:

```c
.pixel_format = PIXFORMAT_JPEG;
.frame_size = FRAMESIZE_QVGA;
.jpeg_quality = 12;
.fb_count = 1;
.fb_location = CAMERA_FB_IN_PSRAM;
```

Mục tiêu đầu tiên:

```text
ESP32-S3 nhận diện được OV2640
            ↓
esp_camera_init() thành công
            ↓
esp_camera_fb_get() lấy được frame
```

Khi ba bước này hoạt động mới nâng độ phân giải hoặc thêm streaming.

# 32. Nguồn tham khảo kỹ thuật

### Espressif `esp32-camera`

Driver camera chính thức:

https://github.com/espressif/esp32-camera

Trong `camera_config_t`, Espressif định nghĩa trực tiếp:

```text
pin_pwdn
pin_reset
pin_xclk
pin_sccb_sda
pin_sccb_scl
pin_d0 ... pin_d7
pin_vsync
pin_href
pin_pclk
xclk_freq_hz
pixel_format
frame_size
jpeg_quality
fb_count
fb_location
grab_mode
```

Ví dụ chính thức của Espressif cũng sử dụng XCLK 20 MHz và hỗ trợ `PIXFORMAT_JPEG`, `YUV422`, `GRAYSCALE`, `RGB565`.

### OV2640 Camera Board 18 pin

Pinout tham khảo theo board 18 chân kiểu Waveshare:

```text
D9, D8, RESET, PWDN,
D7, D6, PCLK, XCLK,
D5, D4, VSYNC, HREF,
D3, D2, SIOC, SIOD,
3.3V, GND
```

### Adafruit OV2640

Adafruit cũng có driver cho OV2640 18-pin header và mô tả các nhóm tín hiệu:

```text
data_pins
PCLK
VSYNC
HREF
XCLK
SIOC
SIOD
```

---

# 33. Ghi chú cuối cùng

Tài liệu này đã được cập nhật theo **pinout chính xác của module OV2640 breakout đỏ 18 chân** mà người dùng cung cấp.

Các điểm đã chốt:

```text
Pin 1  GND
Pin 2  VCC
Pin 3  SCL
Pin 4  VSYNC
Pin 5  SDA/SIO
Pin 6  HREF
Pin 7  D0
Pin 8  RESET
Pin 9  D2
Pin 10 D1
Pin 11 D4
Pin 12 D3
Pin 13 D6
Pin 14 D5
Pin 15 DCLK
Pin 16 D7
Pin 17 PWDN
Pin 18 NC
```

Mapping bus data với `esp32-camera`:

```text
D0 -> pin_d0
D1 -> pin_d1
D2 -> pin_d2
D3 -> pin_d3
D4 -> pin_d4
D5 -> pin_d5
D6 -> pin_d6
D7 -> pin_d7
```

`DCLK` của module:

```text
DCLK -> pin_pclk
```

Module này **không đưa XCLK ra header**, vì vậy không dùng cấu hình XCLK như ở breakout OV2640 loại khác. GPIO12 được nối với RESET của camera trong cấu hình project này.

Với ESP32-S3 N16R8 trong pinout đã cung cấp, mapping GPIO trong tài liệu này là cấu hình mục tiêu mặc định.
