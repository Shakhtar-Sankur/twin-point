// Twin-Point signed field log (v1). Portable C: builds for the ESP32 and on a desktop for testing.
//
// Every tilt reading is packed into 35 fixed little-endian bytes and appended to a SHA-512 hash chain:
//     head_new = SHA-512(head_prev || pack(record))
// so deleting, inserting, reordering or editing any reading changes every later chain value.
// Each upload batch is signed by the node's own Ed25519 key (RFC 8032, via Monocypher) over
//     "TWINPOINT-LOG-v1" || device id (32 bytes, zero padded) || first seq || last seq || chain before || chain after
// The verifier (fieldlog.py) recomputes the chain from the uploaded readings and checks the signature.
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include "monocypher-ed25519.h"

#ifdef __cplusplus
extern "C" {
#endif

#define FL_REC_BYTES 35
#define FL_MSG_BYTES (16 + 32 + 4 + 4 + 64 + 64)

typedef struct {
    uint32_t seq, t;                                   // sequence number, UTC epoch seconds
    float ax, ay, sx, sy, tempC, rh;                   // mean tilt X/Y (deg), their std (deg), temperature, humidity
    uint16_t mv;                                       // battery millivolts
    uint8_t flags;                                     // 1 = satellite-pass reading, 2 = disturbance detected
} FieldRec;

static inline void fl_put32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24); }
static inline void fl_putf(uint8_t *p, float f) { uint32_t v; memcpy(&v, &f, 4); fl_put32(p, v); }

static inline void fl_pack(const FieldRec *r, uint8_t out[FL_REC_BYTES]) {
    fl_put32(out, r->seq); fl_put32(out + 4, r->t);
    fl_putf(out + 8, r->ax); fl_putf(out + 12, r->ay); fl_putf(out + 16, r->sx); fl_putf(out + 20, r->sy);
    fl_putf(out + 24, r->tempC); fl_putf(out + 28, r->rh);
    out[32] = (uint8_t)r->mv; out[33] = (uint8_t)(r->mv >> 8); out[34] = r->flags;
}

static inline void fl_chain(uint8_t head[64], const FieldRec *r) {
    uint8_t buf[64 + FL_REC_BYTES];
    memcpy(buf, head, 64); fl_pack(r, buf + 64);
    crypto_sha512(head, buf, sizeof buf);
}

static inline void fl_batch_msg(uint8_t out[FL_MSG_BYTES], const char *device, uint32_t first, uint32_t last,
                                const uint8_t prev[64], const uint8_t head[64]) {
    memcpy(out, "TWINPOINT-LOG-v1", 16);
    memset(out + 16, 0, 32); size_t n = strlen(device); memcpy(out + 16, device, n > 32 ? 32 : n);
    fl_put32(out + 48, first); fl_put32(out + 52, last);
    memcpy(out + 56, prev, 64); memcpy(out + 120, head, 64);
}

// Chain the batch from `prev` and sign it. `head` receives the new chain value.
static inline void fl_sign_batch(uint8_t sig[64], uint8_t head[64], const uint8_t secret_key[64], const char *device,
                                 const FieldRec *recs, size_t n, const uint8_t prev[64]) {
    uint8_t msg[FL_MSG_BYTES];
    memcpy(head, prev, 64);
    for (size_t i = 0; i < n; i++) fl_chain(head, &recs[i]);
    fl_batch_msg(msg, device, n ? recs[0].seq : 0, n ? recs[n - 1].seq : 0, prev, head);
    crypto_ed25519_sign(sig, secret_key, msg, sizeof msg);
}

#ifdef __cplusplus
}
#endif
