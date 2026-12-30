// Twin-Point bridge sensor box, firmware v0.1
// Every 10 min: 30 s averaged tilt (SCL3300, inclination mode) + temperature/humidity (BME280).
// Every hour: 57 s vibration burst (ADXL355 Z at 500 Hz), Welch spectrum on the device, top 3 peaks 0.5-50 Hz.
// Every hour: upload the stored records over 4G (HTTPS, JSON), then cut modem power. Deep sleep in between.
#include <Arduino.h>
#include <algorithm>
#include <SPI.h>
#include <Wire.h>
#include <Preferences.h>
#include <sys/time.h>
#include "config.h"
#include "adxl355.h"
#include <SCL3300.h>
#include <Adafruit_BME280.h>
#include <arduinoFFT.h>
#define TINY_GSM_MODEM_SIM7600
#define TINY_GSM_RX_BUFFER 1024
#include <TinyGsmClient.h>
#include <ArduinoJson.h>
#ifdef TWINPOINT
#include <esp_system.h>                    // esp_fill_random: hardware random number generator
#include "fieldlog.h"                       // signed, hash-chained field log (Monocypher Ed25519 + SHA-512)
#endif

struct TiltRec { uint32_t t; float ax, ay, sx, sy, tempC, rh; uint16_t mv; uint8_t flags; uint32_t seq; };   // flags: 1 = satellite pass, 2 = disturbance
struct VibRec  { uint32_t t; float rms_mg, f1, f2, f3, a1, a2, a3; };
#define MAX_TILT 144                       // 24 h of readings kept if uploads fail
RTC_DATA_ATTR TiltRec tilt[MAX_TILT];
RTC_DATA_ATTR uint16_t nTilt = 0;
RTC_DATA_ATTR VibRec vib[24];
RTC_DATA_ATTR uint8_t nVib = 0;
RTC_DATA_ATTR uint32_t wakes = 0;
#ifdef TWINPOINT
RTC_DATA_ATTR float lastMeans[6]; RTC_DATA_ATTR uint8_t nMeans = 0;
RTC_DATA_ATTR uint32_t nextSeq = 0;                    // sequence number of the next reading (0 = not loaded yet)
RTC_DATA_ATTR uint8_t chainHead[64];                   // chain value after the last acknowledged upload
static void loadLog() {                                // after power loss: resume the sequence and chain from flash
  if (nextSeq) return;
  Preferences p; p.begin("fieldlog", true);
  nextSeq = p.getUInt("seq_next", 1);
  if (p.getBytes("head", chainHead, 64) != 64) memset(chainHead, 0, 64);
  p.end();
}
static bool nodeKey(uint8_t sk[64]) {                  // the node's own Ed25519 key, made on the device on first boot
  Preferences p; p.begin("fieldlog", false); bool ok = p.getBytes("sk", sk, 64) == 64;
  if (!ok) {
    uint8_t seed[32], pk[32]; esp_fill_random(seed, 32);
    crypto_ed25519_key_pair(sk, pk, seed);             // wipes the seed
    ok = p.putBytes("sk", sk, 64) == 64;
    Serial.print("Twin-Point node public key (register this): ");
    for (int i = 0; i < 32; i++) Serial.printf("%02x", pk[i]);
    Serial.println();
  }
  p.end(); return ok;
}
static uint32_t nextPass(uint32_t now) {               // next Sentinel-1 pass (either direction) at or after now
  uint32_t best = 0xFFFFFFFF;
  for (uint32_t ref : {PASS_ASC_REF, PASS_DSC_REF}) {
    uint32_t n = now <= ref ? ref : ref + ((now - ref + PASS_PERIOD_S - 1) / PASS_PERIOD_S) * PASS_PERIOD_S;
    if (n < best) best = n;
  }
  return best;
}
static bool knocked(float meanDeg) {                   // compare with the median of the last six readings
  bool k = false;
  if (nMeans >= 6) {
    float s[6]; memcpy(s, lastMeans, sizeof s); std::sort(s, s + 6);
    k = fabsf(meanDeg - 0.5f * (s[2] + s[3])) > KNOCK_DEG;
  }
  if (nMeans < 6) lastMeans[nMeans++] = meanDeg; else { memmove(lastMeans, lastMeans + 1, 5 * sizeof(float)); lastMeans[5] = meanDeg; }
  if (k) nMeans = 0;                                   // restart the baseline after a disturbance
  return k;
}
#endif

SCL3300 inc; ADXL355 acc; Adafruit_BME280 bme;
HardwareSerial SerialAT(1);

static uint32_t nowEpoch() { struct timeval tv; gettimeofday(&tv, nullptr); return (uint32_t)tv.tv_sec; }

static uint16_t batteryMv() { return (uint16_t)(analogReadMilliVolts(PIN_VBAT_ADC) * 2); }

static void readTilt(uint8_t flags = 0) {
  double sx = 0, sy = 0, sxx = 0, syy = 0; int n = 0;
  uint32_t t0 = millis();
  while (millis() - t0 < TILT_SECONDS * 1000UL) {
    if (inc.available()) {
      double x = inc.getCalculatedAngleX(), y = inc.getCalculatedAngleY();
      sx += x; sy += y; sxx += x * x; syy += y * y; n++;
    } else { inc.reset(); }
    delay(100);
  }
  TiltRec r{};
  r.t = nowEpoch(); r.mv = batteryMv();
  if (n > 1) {
    r.ax = sx / n; r.ay = sy / n;
    r.sx = sqrt(fmax(0.0, sxx / n - r.ax * r.ax)); r.sy = sqrt(fmax(0.0, syy / n - r.ay * r.ay));
  } else { r.ax = r.ay = NAN; }
  r.tempC = bme.readTemperature(); r.rh = bme.readHumidity(); r.flags = flags;
#ifdef TWINPOINT
  loadLog(); r.seq = nextSeq++;
  if (!isnan(r.ax) && knocked(SPAN_AXIS == 'X' ? r.ax : r.ay)) r.flags |= 2;
#endif
  if (nTilt < MAX_TILT) tilt[nTilt++] = r;
  else { memmove(tilt, tilt + 1, sizeof(TiltRec) * (MAX_TILT - 1)); tilt[MAX_TILT - 1] = r; }
}

static void readVibration() {
  const uint16_t N = 4096; const uint16_t NB = N / 2;
  float *re = (float *)malloc(N * sizeof(float)), *im = (float *)malloc(N * sizeof(float));
  float *psd = (float *)calloc(NB, sizeof(float));
  if (!re || !im || !psd) { free(re); free(im); free(psd); return; }
  acc.setRate(VIB_HZ); acc.start(); delay(50);
  double sumsq = 0; uint32_t cnt = 0;
  for (int b = 0; b < VIB_BLOCKS; b++) {
    double mean = 0;
    for (uint16_t i = 0; i < N; i++) { while (!acc.ready()) {} re[i] = acc.zG() * 1000.0f; mean += re[i]; }
    mean /= N;
    for (uint16_t i = 0; i < N; i++) { re[i] -= mean; im[i] = 0; sumsq += re[i] * re[i]; cnt++; }
    ArduinoFFT<float> fft(re, im, N, (float)VIB_HZ);
    fft.windowing(FFTWindow::Hann, FFTDirection::Forward);
    fft.compute(FFTDirection::Forward);
    fft.complexToMagnitude();
    for (uint16_t k = 0; k < NB; k++) psd[k] += re[k] * re[k] / VIB_BLOCKS;
  }
  acc.stop();
  VibRec v{}; v.t = nowEpoch(); v.rms_mg = sqrt(sumsq / cnt);
  float df = (float)VIB_HZ / N; float best[3] = {0, 0, 0}, bf[3] = {0, 0, 0};
  for (uint16_t k = 2; k < NB - 1; k++) {
    float f = k * df; if (f < 0.5f || f > 50.0f) continue;
    if (psd[k] > psd[k - 1] && psd[k] >= psd[k + 1]) {          // local maximum
      for (int j = 0; j < 3; j++) if (psd[k] > best[j]) {
        for (int m = 2; m > j; m--) { best[m] = best[m - 1]; bf[m] = bf[m - 1]; }
        best[j] = psd[k]; bf[j] = f; break;
      }
    }
  }
  v.f1 = bf[0]; v.f2 = bf[1]; v.f3 = bf[2]; v.a1 = sqrt(best[0]); v.a2 = sqrt(best[1]); v.a3 = sqrt(best[2]);
  if (nVib < 24) vib[nVib++] = v; else { memmove(vib, vib + 1, sizeof(VibRec) * 23); vib[23] = v; }
  free(re); free(im); free(psd);
}

static bool upload() {
  Preferences p; p.begin("node", true); String key = p.getString("key", ""); p.end();
#ifdef TWINPOINT
  uint8_t head[64];                                        // chain value after this batch (saved only if the upload succeeds)
#endif
  if (key.length() == 0) return false;                     // not provisioned
  digitalWrite(PIN_MODEM_POWER, HIGH); delay(500);
  pinMode(PIN_MODEM_PWRKEY, OUTPUT); digitalWrite(PIN_MODEM_PWRKEY, HIGH); delay(600); digitalWrite(PIN_MODEM_PWRKEY, LOW);
  SerialAT.begin(115200, SERIAL_8N1, PIN_MODEM_RX, PIN_MODEM_TX);
  TinyGsm modem(SerialAT); bool ok = false;
  if (modem.restart() && modem.waitForNetwork(60000L) && modem.gprsConnect(APN)) {
    int y, mo, d, h, mi, s; float tz;
    if (modem.getNetworkTime(&y, &mo, &d, &h, &mi, &s, &tz) && y > 2025) {   // keep the clock right
      struct tm t = {}; t.tm_year = y - 1900; t.tm_mon = mo - 1; t.tm_mday = d; t.tm_hour = h; t.tm_min = mi; t.tm_sec = s;
      time_t e = mktime(&t) - (time_t)(tz * 3600); struct timeval tv = {e, 0}; settimeofday(&tv, nullptr);
    }
    JsonDocument doc; doc["device"] = DEVICE_ID; doc["span_axis"] = String(SPAN_AXIS); doc["fw"] = "0.2";
#ifdef TWINPOINT
    doc["kind"] = "twinpoint";
#endif
    JsonArray ta = doc["tilt"].to<JsonArray>();
#ifdef TWINPOINT
    // sign this batch: chain every reading from the last acknowledged chain value, then sign the header
    uint8_t sk[64], sig[64]; char hex[129];
    static FieldRec fr[MAX_TILT];
    for (int i = 0; i < nTilt; i++) fr[i] = FieldRec{tilt[i].seq, tilt[i].t, tilt[i].ax, tilt[i].ay, tilt[i].sx, tilt[i].sy, tilt[i].tempC, tilt[i].rh, tilt[i].mv, tilt[i].flags};
    if (!nodeKey(sk)) { modem.poweroff(); digitalWrite(PIN_MODEM_POWER, LOW); return false; }
    loadLog(); fl_sign_batch(sig, head, sk, DEVICE_ID, fr, nTilt, chainHead); crypto_wipe(sk, 64);
    auto tohex = [&](const uint8_t *b, int n) { for (int i = 0; i < n; i++) sprintf(hex + 2 * i, "%02x", b[i]); hex[2 * n] = 0; return String(hex); };
    doc["first"] = nTilt ? tilt[0].seq : 0; doc["last"] = nTilt ? tilt[nTilt - 1].seq : 0;
    doc["chain_prev"] = tohex(chainHead, 64); doc["chain_head"] = tohex(head, 64); doc["sig"] = tohex(sig, 64);
#endif
    for (int i = 0; i < nTilt; i++) { JsonArray r = ta.add<JsonArray>();
#ifdef TWINPOINT
      r.add(tilt[i].seq);
#endif
      r.add(tilt[i].t); r.add(tilt[i].ax); r.add(tilt[i].ay); r.add(tilt[i].sx); r.add(tilt[i].sy); r.add(tilt[i].tempC); r.add(tilt[i].rh); r.add(tilt[i].mv); r.add(tilt[i].flags); }
    JsonArray va = doc["vib"].to<JsonArray>();
    for (int i = 0; i < nVib; i++) { JsonArray r = va.add<JsonArray>();
      r.add(vib[i].t); r.add(vib[i].rms_mg); r.add(vib[i].f1); r.add(vib[i].f2); r.add(vib[i].f3); r.add(vib[i].a1); r.add(vib[i].a2); r.add(vib[i].a3); }
    String body; serializeJson(doc, body);
    // HTTPS through the modem's own HTTP(S) stack (SIM7600 AT+HTTP commands); TLS runs on the modem.
    String url = String("https://") + ENDPOINT_HOST + ENDPOINT_PATH;
    modem.sendAT(GF("+HTTPINIT")); modem.waitResponse(5000);
    modem.sendAT(GF("+HTTPPARA=\"URL\",\""), url, GF("\"")); modem.waitResponse(5000);
    modem.sendAT(GF("+HTTPPARA=\"CONTENT\",\"application/json\"")); modem.waitResponse(5000);
    modem.sendAT(GF("+HTTPPARA=\"USERDATA\",\"X-Device-Key: "), key, GF("\"")); modem.waitResponse(5000);
    modem.sendAT(GF("+HTTPDATA="), body.length(), GF(",20000"));
    if (modem.waitResponse(10000, GF("DOWNLOAD")) == 1) {
      modem.stream.print(body); modem.waitResponse(20000);
      modem.sendAT(GF("+HTTPACTION=1")); modem.waitResponse(5000);
      String line;   // +HTTPACTION: 1,<status>,<length>
      if (modem.waitResponse(60000, GF("+HTTPACTION:")) == 1) { line = modem.stream.readStringUntil('\n'); line.trim(); }
      int c1 = line.indexOf(','), c2 = line.indexOf(',', c1 + 1);
      int status = (c1 > 0 && c2 > c1) ? line.substring(c1 + 1, c2).toInt() : 0;
      ok = status >= 200 && status < 300;
    }
    modem.sendAT(GF("+HTTPTERM")); modem.waitResponse(5000);
    modem.gprsDisconnect();
  }
  modem.poweroff(); digitalWrite(PIN_MODEM_POWER, LOW);
#ifdef TWINPOINT
  if (ok && nTilt) {                                        // the server has the batch: move the chain forward and save it
    memcpy(chainHead, head, 64);
    Preferences p; p.begin("fieldlog", false); p.putBytes("head", chainHead, 64); p.putUInt("seq_next", tilt[nTilt - 1].seq + 1); p.end();
  }
#endif
  if (ok) { nTilt = 0; nVib = 0; }                          // keep everything if the upload failed
  return ok;
}

void setup() {
  wakes++;
  pinMode(PIN_SENSOR_POWER, OUTPUT); digitalWrite(PIN_SENSOR_POWER, HIGH);
  pinMode(PIN_MODEM_POWER, OUTPUT); digitalWrite(PIN_MODEM_POWER, LOW);
  delay(50);
  SPI.begin(PIN_SCK, PIN_MISO, PIN_MOSI);
  Wire.begin(PIN_SDA, PIN_SCL);
  bme.begin(0x76);
  bool urgent = false;
  if (inc.begin(SPI, PIN_CS_INC)) {
    inc.setMode(4); delay(200);                        // mode 4: inclination, lowest noise
#ifdef TWINPOINT
    uint32_t now = nowEpoch(), np = nextPass(now);
    bool inPass = now > 1767225600UL && np - now <= PASS_WINDOW_S / 2 + 60;   // clock set (after 2026-01-01) and a pass is due
    if (inPass) { for (int i = 0; i < PASS_WINDOW_S / 60; i++) readTilt(1); }   // one 30 s reading per minute across the pass
    else readTilt();
    if (nTilt && (tilt[nTilt - 1].flags & 2)) urgent = true;                  // disturbance: send at once
#else
    readTilt();
#endif
  }
  if (wakes % VIB_EVERY_N_WAKES == 0 && acc.begin(PIN_CS_ACC, SPI)) readVibration();
  digitalWrite(PIN_SENSOR_POWER, LOW);
  if (urgent || wakes % UPLOAD_EVERY_N == 0 || nTilt >= MAX_TILT - 6) upload();
  uint64_t sleepS = (uint64_t)WAKE_MINUTES * 60ULL;
#ifdef TWINPOINT
  uint32_t now2 = nowEpoch();
  if (now2 > 1767225600UL) {                           // wake exactly at the start of the next pass window if it comes sooner
    uint32_t start = nextPass(now2 + PASS_WINDOW_S / 2) - PASS_WINDOW_S / 2;
    if (start > now2 && start - now2 < sleepS) sleepS = start - now2;
  }
#endif
  esp_sleep_enable_timer_wakeup(sleepS * 1000000ULL);
  esp_deep_sleep_start();
}

void loop() {}
