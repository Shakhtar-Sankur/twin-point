#pragma once
#include <Arduino.h>
#include <SPI.h>
// Minimal ADXL355 driver (Analog Devices datasheet Rev. D register map). Range +-2 g: 3.9 ug/LSB.
class ADXL355 {
 public:
  bool begin(uint8_t cs, SPIClass &spi) {
    cs_ = cs; spi_ = &spi; pinMode(cs_, OUTPUT); digitalWrite(cs_, HIGH);
    write(0x2F, 0x52); delay(10);                    // RESET
    if (read(0x00) != 0xAD || read(0x02) != 0xED) return false;  // DEVID_AD, PARTID
    write(0x2C, 0x81);                                // RANGE: +-2 g (I2C high-speed bit left as default)
    return true;
  }
  void setRate(uint16_t hz) {                         // FILTER register ODR_LPF code: 4000 Hz >> n
    uint8_t n = 0; uint16_t f = 4000; while (f > hz && n < 10) { f >>= 1; n++; }
    write(0x28, n & 0x0F);
  }
  void start() { write(0x2D, 0x00); }                 // POWER_CTL: measurement mode
  void stop()  { write(0x2D, 0x01); }                 // standby
  bool ready() { return read(0x04) & 0x01; }          // STATUS.DATA_RDY
  float zG() {                                        // ZDATA3..1, 20-bit two's complement
    uint8_t b[3]; burst(0x0E, b, 3);
    int32_t v = ((int32_t)b[0] << 12) | ((int32_t)b[1] << 4) | (b[2] >> 4);
    if (v & 0x80000) v -= 0x100000;
    return v * 3.9e-6f;
  }
 private:
  uint8_t cs_; SPIClass *spi_;
  void write(uint8_t a, uint8_t v) { tx(); spi_->transfer(a << 1); spi_->transfer(v); end(); }
  uint8_t read(uint8_t a) { tx(); spi_->transfer((a << 1) | 1); uint8_t v = spi_->transfer(0); end(); return v; }
  void burst(uint8_t a, uint8_t *b, int n) { tx(); spi_->transfer((a << 1) | 1); for (int i = 0; i < n; i++) b[i] = spi_->transfer(0); end(); }
  void tx() { spi_->beginTransaction(SPISettings(5000000, MSBFIRST, SPI_MODE0)); digitalWrite(cs_, LOW); }
  void end() { digitalWrite(cs_, HIGH); spi_->endTransaction(); }
};
