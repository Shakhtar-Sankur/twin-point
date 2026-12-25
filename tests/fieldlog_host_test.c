// Host test: the firmware's fieldlog.h must give the same chain and signature as fieldlog.py.
// Reads: line 1 = 32-byte seed (hex), line 2 = device id, line 3 = chain_prev (hex),
// then one record per line: seq t ax ay sx sy tempC rh mv flags (floats as hex bit patterns).
#include <stdio.h>
#include <stdlib.h>
#include "fieldlog.h"
static void hex2(const char *h, uint8_t *o, size_t n) { for (size_t i = 0; i < n; i++) { unsigned v; sscanf(h + 2 * i, "%2x", &v); o[i] = (uint8_t)v; } }
static float bits(const char *h) { uint32_t v = (uint32_t)strtoul(h, NULL, 16); float f; memcpy(&f, &v, 4); return f; }
int main(void) {
    char seedh[80], dev[64], prevh[160]; uint8_t seed[32], sk[64], pk[32], prev[64], head[64], sig[64];
    if (scanf("%79s %63s %159s", seedh, dev, prevh) != 3) return 2;
    hex2(seedh, seed, 32); hex2(prevh, prev, 64); crypto_ed25519_key_pair(sk, pk, seed);
    FieldRec r[64]; size_t n = 0; char f[8][16]; unsigned seq, t, mv, fl;
    while (n < 64 && scanf("%u %u %15s %15s %15s %15s %15s %15s %u %u", &seq, &t, f[0], f[1], f[2], f[3], f[4], f[5], &mv, &fl) == 10) {
        r[n].seq = seq; r[n].t = t; r[n].ax = bits(f[0]); r[n].ay = bits(f[1]); r[n].sx = bits(f[2]); r[n].sy = bits(f[3]);
        r[n].tempC = bits(f[4]); r[n].rh = bits(f[5]); r[n].mv = (uint16_t)mv; r[n].flags = (uint8_t)fl; n++;
    }
    fl_sign_batch(sig, head, sk, dev, r, n, prev);
    for (int i = 0; i < 32; i++) { printf("%02x", pk[i]); }
    printf("\n");
    for (int i = 0; i < 64; i++) { printf("%02x", head[i]); }
    printf("\n");
    for (int i = 0; i < 64; i++) { printf("%02x", sig[i]); }
    printf("\n");
    return 0;
}
