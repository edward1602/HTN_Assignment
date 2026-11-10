#pragma once
#include <stdint.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <stdlib.h>
typedef void* SemaphoreHandle_t;
#define portMAX_DELAY 0xFFFFFFFF
inline SemaphoreHandle_t xSemaphoreCreateMutex() { return (void*)1; }
inline int xSemaphoreTake(SemaphoreHandle_t, uint32_t) { return 1; }
inline int xSemaphoreGive(SemaphoreHandle_t) { return 1; }
extern uint32_t g_now;
inline uint32_t millis() { return g_now; }
struct MockSerial { void printf(const char* f, ...) { va_list a; va_start(a, f); vprintf(f, a); va_end(a);} };
extern MockSerial Serial;
