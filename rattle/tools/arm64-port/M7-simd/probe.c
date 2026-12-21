// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
extern void probe(uint8_t *dst, uint8_t *src);

int main(void) {
    uint8_t d[16], m[16];
    for (unsigned x = 0; x < 256; x++) {
        for (unsigned y = 0; y < 256; y++) {
            for (unsigned i = 0; i < 16; i++) {
                d[i] = x + 17*i;
                m[i] = y + 29*i;
            }
            probe(d, m);
            for (unsigned i = 0; i < 16; i++) {
                uint8_t a = x + 17*i, b = y + 29*i;
                if (d[i] != (a ^ b) || m[i] != b) return 1;
            }
        }
    }
    return 0;
}
