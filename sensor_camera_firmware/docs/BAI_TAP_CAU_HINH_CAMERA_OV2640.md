# Bài tập cấu hình camera OV2640 với ESP32-S3 N16R8

> Tài liệu thực hành camera từ giai đoạn đầu. Cây thư mục và `main.c` ở bên dưới là ví dụ lịch sử; cấu trúc firmware đang dùng nằm trong [README](../README.md).

## 1. Mục tiêu

Sau bài này, bạn có thể:

- Hiểu cấu trúc component của một project ESP-IDF.
- Ánh xạ chân OV2640 vào `camera_config_t`.
- Cấu hình Flash 16 MB và Octal PSRAM 8 MB.
- Khởi tạo camera bằng `esp_camera_init()`.
- Chụp một ảnh bằng `esp_camera_fb_get()`.
- Đọc thông tin ảnh và trả framebuffer đúng cách.
- Tùy chọn lưu một ảnh JPEG vào SPIFFS.

Bài tập chỉ dùng các chức năng camera cơ bản. Component `camera_stream` của project
không cần thiết để hoàn thành bài.

## 2. Cấu trúc project

Source hiện tại được chia thành các component:

```text
Module_ov2640/
├── CMakeLists.txt
├── sdkconfig
├── main/
│   ├── CMakeLists.txt
│   └── main.c
├── components/
│   ├── ov2640_camera/
│   │   ├── CMakeLists.txt
│   │   ├── idf_component.yml
│   │   ├── camera.c
│   │   ├── camera_pins.h
│   │   └── include/
│   │       └── camera.h
│   └── camera_stream/
│       ├── CMakeLists.txt
│       ├── stream_server.c
│       └── include/
│           └── stream_server.h
└── docs/
```

Vai trò của từng phần:

| Thành phần | Vai trò |
|---|---|
| `main` | Điểm bắt đầu của ứng dụng |
| `ov2640_camera` | Cấu hình chân và cung cấp API camera đơn giản |
| `camera_stream` | Wi-Fi và HTTP; không dùng trong bài cơ bản |
| `esp32-camera` | Driver camera do Espressif cung cấp |

`camera.h` nằm trong thư mục `include/` vì component khác cần sử dụng nó.
`camera_pins.h` là chi tiết phần cứng nội bộ nên được giữ private trong component
`ov2640_camera`.

## 3. Phần cứng mục tiêu

- Board: ESP32-S3 N16R8.
- Flash: 16 MB.
- PSRAM: 8 MB Octal.
- Camera: OV2640 breakout 18 chân.
- Định dạng ảnh: JPEG.

### Bảng nối chân

| Tín hiệu OV2640 | GPIO ESP32-S3 | Trường cấu hình |
|---|---:|---|
| D0 | 4 | `pin_d0` |
| D1 | 5 | `pin_d1` |
| D2 | 6 | `pin_d2` |
| D3 | 7 | `pin_d3` |
| D4 | 8 | `pin_d4` |
| D5 | 9 | `pin_d5` |
| D6 | 10 | `pin_d6` |
| D7 | 11 | `pin_d7` |
| DCLK/PCLK | 13 | `pin_pclk` |
| VSYNC | 14 | `pin_vsync` |
| HREF | 15 | `pin_href` |
| SIOD/SDA | 16 | `pin_sccb_sda` |
| SIOC/SCL | 17 | `pin_sccb_scl` |
| PWDN | 18 | `pin_pwdn` |
| RESET | 12 | `pin_reset` |
| VCC | 3V3 | Nguồn |
| GND | GND | Mass chung |

Module đang dùng không đưa XCLK ra header. Vì vậy phải gán:

```c
.pin_xclk = -1,
```

Không được bỏ trống trường này. Trong phép khởi tạo struct của C, trường bị bỏ trống
có giá trị `0`, khiến driver có thể hiểu nhầm GPIO0 là chân XCLK.

## 4. Bài tập 1: kiểm tra cấu hình project

Mở `idf.py menuconfig` và kiểm tra:

1. Target là `esp32s3`.
2. Flash size là `16 MB`.
3. External RAM được bật.
4. PSRAM line mode là `Octal`.
5. Có thể bắt đầu với PSRAM speed `40 MHz` để ưu tiên ổn định.

Các giá trị tương ứng trong `sdkconfig`:

```text
CONFIG_ESPTOOLPY_FLASHSIZE_16MB=y
CONFIG_SPIRAM=y
CONFIG_SPIRAM_MODE_OCT=y
CONFIG_SPIRAM_SPEED_40M=y
```

Nếu chọn nhầm Quad PSRAM, board thường dừng trước `app_main()` với lỗi:

```text
quad_psram: PSRAM chip is not connected, or wrong PSRAM line mode
Failed to init external RAM
```

## 5. Bài tập 2: khai báo dependency

Quan sát file `components/ov2640_camera/idf_component.yml`:

```yaml
dependencies:
  idf:
    version: ">=4.1.0"
  espressif/esp32-camera: "*"
```

Trả lời các câu hỏi:

1. Vì sao dependency `esp32-camera` thuộc component `ov2640_camera`?
2. Vì sao `main` không cần khai báo trực tiếp dependency này?
3. Dấu `*` có lợi và có rủi ro gì khi driver phát hành phiên bản mới?

Gợi ý: component nào trực tiếp include `esp_camera.h` và gọi API của driver thì
component đó nên khai báo dependency.

## 6. Bài tập 3: tự khai báo chân camera

Mở `components/ov2640_camera/camera_pins.h`, sau đó tự điền các GPIO dựa trên
bảng nối chân ở phần 3.

Khung bài tập:

```c
#pragma once

#define CAM_PIN_D0       /* TODO */
#define CAM_PIN_D1       /* TODO */
#define CAM_PIN_D2       /* TODO */
#define CAM_PIN_D3       /* TODO */
#define CAM_PIN_D4       /* TODO */
#define CAM_PIN_D5       /* TODO */
#define CAM_PIN_D6       /* TODO */
#define CAM_PIN_D7       /* TODO */

#define CAM_PIN_PCLK     /* TODO */
#define CAM_PIN_VSYNC    /* TODO */
#define CAM_PIN_HREF     /* TODO */

#define CAM_PIN_SIOD     /* TODO */
#define CAM_PIN_SIOC     /* TODO */

#define CAM_PIN_PWDN     /* TODO */
#define CAM_PIN_RESET    /* TODO */
```

Câu hỏi tự kiểm tra:

- DCLK trên module phải nối vào `pin_pclk` hay `pin_xclk`?
- SIOD và SIOC có cùng chức năng với bus dữ liệu D0-D7 không?
- Vì sao GND của camera và ESP32-S3 phải nối chung?

## 7. Bài tập 4: cấu hình `camera_config_t`

Để học và kiểm tra phần cứng, hãy bắt đầu bằng cấu hình nhẹ:

```c
camera_config_t config = {
    .pin_pwdn = CAM_PIN_PWDN,
    .pin_reset = CAM_PIN_RESET,
    .pin_xclk = -1,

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
    .xclk_freq_hz = 20000000,

    .pixel_format = PIXFORMAT_JPEG,
    .frame_size = FRAMESIZE_QVGA,
    .jpeg_quality = 12,
    .fb_count = 1,
    .fb_location = CAMERA_FB_IN_PSRAM,
    .grab_mode = CAMERA_GRAB_WHEN_EMPTY,
};
```

Ý nghĩa các trường quan trọng:

| Trường | Ý nghĩa |
|---|---|
| `pixel_format` | Định dạng dữ liệu camera trả về |
| `frame_size` | Độ phân giải ảnh |
| `jpeg_quality` | `0-63`; số càng nhỏ thì chất lượng càng cao và file càng lớn |
| `fb_count` | Số framebuffer được cấp phát |
| `fb_location` | Nơi lưu framebuffer, ưu tiên PSRAM |
| `grab_mode` | Cách driver lấy và xếp frame |
| `jpeg_buffer_size` | Giới hạn buffer JPEG tùy chọn; `0` để driver tự tính |

Mục tiêu đầu tiên không phải chất lượng tối đa. Mục tiêu là nhận được một frame
JPEG hợp lệ. Sau khi QVGA hoạt động, thử lần lượt:

```text
QVGA  =  320 x 240
VGA   =  640 x 480
SVGA  =  800 x 600
XGA   = 1024 x 768
SXGA  = 1280 x 1024
UXGA  = 1600 x 1200
```

Chỉ tăng một thông số mỗi lần để biết thay đổi nào gây lỗi.

## 8. Bài tập 5: viết ba hàm camera cơ bản

Public API trong `camera.h`:

```c
esp_err_t camera_init(void);
camera_fb_t *camera_capture(void);
void camera_release(camera_fb_t *fb);
```

### 8.1 Khởi tạo

Sau khi điền `camera_config_t`, gọi:

```c
esp_err_t err = esp_camera_init(&config);
if (err != ESP_OK)
{
    ESP_LOGE(TAG, "esp_camera_init failed: 0x%x", err);
    return err;
}
```

### 8.2 Chụp ảnh

```c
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
```

`camera_fb_t` chứa các thông tin chính:

```text
fb->buf       địa chỉ dữ liệu ảnh
fb->len       số byte của ảnh
fb->width     chiều rộng
fb->height    chiều cao
fb->format    định dạng pixel
```

### 8.3 Trả framebuffer

```c
void camera_release(camera_fb_t *fb)
{
    if (fb != NULL)
    {
        esp_camera_fb_return(fb);
    }
}
```

Sau khi gọi `camera_release(fb)`, không được đọc `fb->buf` hoặc các trường khác
của `fb` nữa.

## 9. Bài tập 6: chụp một ảnh trong `app_main`

Để tập trung vào camera, tạm thời bỏ `stream_server_start()` khỏi `main.c` và dùng:

```c
#include "esp_log.h"

#include "camera.h"

static const char *TAG = "main";

void app_main(void)
{
    ESP_ERROR_CHECK(camera_init());

    camera_fb_t *fb = camera_capture();
    if (fb == NULL)
    {
        return;
    }

    ESP_LOGI(TAG, "Image: %zux%zu, %zu bytes, format=%d",
             fb->width, fb->height, fb->len, fb->format);

    camera_release(fb);
}
```

`main/CMakeLists.txt` tối giản cho bài này:

```cmake
idf_component_register(
    SRCS "main.c"
    INCLUDE_DIRS "."
    REQUIRES ov2640_camera
)
```

Kết quả mong đợi:

```text
I camera: Camera initialized
I main: Image: 320x240, ... bytes, format=...
```

## 10. Bài tập 7: kiểm tra JPEG hợp lệ

Một file JPEG thường bắt đầu bằng marker `FF D8` và kết thúc bằng `FF D9`.
Hãy kiểm tra trước khi trả framebuffer:

```c
bool has_soi = fb->len >= 2 &&
               fb->buf[0] == 0xFF &&
               fb->buf[1] == 0xD8;

bool has_eoi = fb->len >= 2 &&
               fb->buf[fb->len - 2] == 0xFF &&
               fb->buf[fb->len - 1] == 0xD9;

ESP_LOGI(TAG, "JPEG markers: SOI=%d, EOI=%d", has_soi, has_eoi);
```

Câu hỏi:

1. Điều gì xảy ra nếu buffer không có EOI?
2. Vì sao chất lượng JPEG quá cao có thể làm lỗi xuất hiện thường xuyên hơn?
3. Khi gặp lỗi, nên giảm `jpeg_quality` hay tăng giá trị số của nó?

## 11. Bài mở rộng: lưu một ảnh vào SPIFFS

Phần này là tùy chọn. Ảnh được lưu trong flash của ESP32-S3, chưa tự động xuất hiện
trên máy tính.

### 11.1 Tạo partition table

Tạo file `partitions.csv` ở thư mục gốc:

```csv
# Name,   Type, SubType, Offset,   Size
nvs,      data, nvs,     0x9000,   0x6000
phy_init, data, phy,     0xf000,   0x1000
factory,  app,  factory, 0x10000,  2M
storage,  data, spiffs,           10M
```

Trong `menuconfig`, chọn custom partition table và đặt tên file là
`partitions.csv`.

### 11.2 Thêm dependency SPIFFS

```cmake
idf_component_register(
    SRCS "main.c"
    INCLUDE_DIRS "."
    REQUIRES ov2640_camera spiffs
)
```

### 11.3 Mount filesystem

```c
#include "esp_spiffs.h"

static esp_err_t storage_init(void)
{
    const esp_vfs_spiffs_conf_t config = {
        .base_path = "/spiffs",
        .partition_label = "storage",
        .max_files = 3,
        .format_if_mount_failed = true,
    };

    return esp_vfs_spiffs_register(&config);
}
```

### 11.4 Ghi JPEG

```c
#include <stdio.h>

static esp_err_t save_jpeg(const char *path, const camera_fb_t *fb)
{
    FILE *file = fopen(path, "wb");
    if (file == NULL)
    {
        return ESP_FAIL;
    }

    size_t written = fwrite(fb->buf, 1, fb->len, file);
    fclose(file);

    return written == fb->len ? ESP_OK : ESP_FAIL;
}
```

Thứ tự sử dụng:

```c
ESP_ERROR_CHECK(storage_init());
ESP_ERROR_CHECK(camera_init());

camera_fb_t *fb = camera_capture();
if (fb != NULL)
{
    esp_err_t err = save_jpeg("/spiffs/photo.jpg", fb);
    ESP_LOGI(TAG, "Save result: %s", esp_err_to_name(err));
    camera_release(fb);
}
```

Chỉ trả framebuffer sau khi `fwrite()` đã hoàn thành. Không ghi ảnh liên tục trong
vòng lặp nhanh vì flash có giới hạn số lần ghi.

## 12. Bảng xử lý lỗi

| Log | Nguyên nhân thường gặp | Việc cần kiểm tra |
|---|---|---|
| `wrong PSRAM line mode` | Chọn Quad thay vì Octal | Menuconfig PSRAM mode |
| `Camera probe failed` | SCCB, nguồn, reset hoặc clock | SIOD, SIOC, 3V3, GND |
| `NO-SOI` | Dữ liệu đầu frame bị mất | Dây data, PCLK, độ phân giải |
| `NO-EOI` | Frame bị cắt hoặc buffer không đủ | Chất lượng JPEG, buffer, tín hiệu |
| `Failed to get frame: timeout` | Không nhận được frame hợp lệ | Hạ độ phân giải và kiểm tra dây |
| `Capture failed` | `esp_camera_fb_get()` trả `NULL` | Xem lỗi camera ngay phía trên |

Quy trình tìm lỗi nên là:

1. Dùng `QVGA`, JPEG quality `12`, một framebuffer.
2. Xác nhận SOI và EOI hợp lệ.
3. Tăng độ phân giải từng bước.
4. Chỉ sau đó giảm `jpeg_quality` để tăng chất lượng.
5. Mỗi lần chỉ thay đổi một thông số.

## 13. Câu hỏi tổng kết

1. Vì sao `jpeg_quality = 8` cho chất lượng cao hơn `jpeg_quality = 20`?
2. Vì sao camera cần PSRAM ở độ phân giải cao?
3. Khi nào nên dùng `fb_count = 1`?
4. `CAMERA_GRAB_WHEN_EMPTY` khác gì cách lấy frame mới nhất?
5. Vì sao luôn phải gọi `camera_release()`?
6. Vì sao `camera_pins.h` không đặt trong thư mục public `include/`?
7. Component `camera_stream` phụ thuộc `ov2640_camera` theo cách nào?

## 14. Tiêu chí hoàn thành

- [ ] Project build được với target ESP32-S3.
- [ ] PSRAM Octal khởi tạo thành công.
- [ ] Camera được nhận diện.
- [ ] Chụp được một frame QVGA JPEG.
- [ ] Log đúng kích thước và dung lượng frame.
- [ ] Kiểm tra được marker SOI và EOI.
- [ ] Trả framebuffer sau khi sử dụng.
- [ ] Nâng được ít nhất một mức độ phân giải.
- [ ] Tùy chọn: lưu được `/spiffs/photo.jpg`.
