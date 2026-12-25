#pragma once
// ---- Site and device settings (edit per box; no secrets are stored in the source) ----
#define DEVICE_ID          "SB-0001"
#define SPAN_AXIS          'X'        // which tilt axis lies along the bridge span after mounting
#define WAKE_MINUTES       10         // tilt reading every 10 minutes
#define TILT_SECONDS       30         // averaging window for each tilt reading
#define VIB_EVERY_N_WAKES  6          // vibration burst once an hour
#define VIB_HZ             500        // ADXL355 output data rate used for the burst
#define VIB_BLOCKS         7          // Welch blocks of 4096 samples (about 57 s at 500 Hz)
#define UPLOAD_EVERY_N     6          // upload once an hour
#define APN                "internet" // set per SIM operator
#define ENDPOINT_HOST      "example.invalid"   // set at install; HTTPS only
#define ENDPOINT_PATH      "/ingest"
// The per-device key is written to flash (NVS) at install time, never into the source.

// ---- Pins (ESP32-WROOM-32E) ----
#define PIN_SCK   18
#define PIN_MISO  19
#define PIN_MOSI  23
#define PIN_CS_INC 5     // SCL3300 inclinometer
#define PIN_CS_ACC 17    // ADXL355 accelerometer
#define PIN_SDA   21     // BME280
#define PIN_SCL   22
#define PIN_MODEM_TX  27
#define PIN_MODEM_RX  26
#define PIN_MODEM_PWRKEY 4
#define PIN_MODEM_POWER  25   // MOSFET that cuts modem power between uploads
#define PIN_SENSOR_POWER 33   // MOSFET that cuts sensor power during sleep
#define PIN_VBAT_ADC     34   // battery voltage through a 1:2 divider

#ifdef TWINPOINT
// ---- Twin-Point: Sentinel-1 passes over the site (Kolkata values; set per site) ----
#define PASS_PERIOD_S      (12UL * 86400UL)       // Sentinel-1 repeat cycle
#define PASS_ASC_REF       1797855120UL           // 2026-12-21 12:12:00 UTC, track 12 ascending
#define PASS_DSC_REF       1798070641UL           // 2026-12-24 00:04:01 UTC, track 48 descending
#define PASS_WINDOW_S      600                    // dense readings from 5 min before to 5 min after a pass
#define KNOCK_DEG          0.05f                  // sudden change in mean tilt treated as a disturbance
#endif
