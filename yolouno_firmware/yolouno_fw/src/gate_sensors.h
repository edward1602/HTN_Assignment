#pragma once
void gs_init();
void gs_update();            // goi moi ~10 ms
bool gs_inBlocked();         // F_IN (ngoai) dang bi chan (da debounce)
bool gs_outBlocked();        // F_OUT (trong) dang bi chan
bool gs_inFault();           // bi chan lien tuc > SENSOR_STUCK_MS
bool gs_outFault();
