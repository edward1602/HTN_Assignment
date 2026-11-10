#pragma once
void servo_init();
void servo_open();          // dat dich = mo (quay muot trong servo_tick)
void servo_close();
void servo_tick();          // goi moi ~10 ms
bool servo_atTarget();
bool servo_targetOpen();
bool servo_posClosed();
const char* servo_stateName();   // CLOSED / OPEN / MOVING
