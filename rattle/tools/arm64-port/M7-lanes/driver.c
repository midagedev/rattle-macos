// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef void (*Operation)(uint64_t *);
#include "cases.h"

int main(void) {
    uint64_t seed = 1;
    for (unsigned i = 0; i < sizeof cases / sizeof cases[0]; ++i) {
        for (unsigned trial = 0; trial < 4096; ++trial) {
            _Alignas(16) uint64_t v[8], expected[8];
            for (unsigned j = 0; j < 8; ++j) {
                seed = seed * UINT64_C(6364136223846793005) + 1;
                v[j] = trial == 0 ? 0 : trial == 1 ? UINT64_MAX :
                    trial <= 65 ? UINT64_C(1) << ((trial + j) % 64) : seed;
            }
            memcpy(expected, v, sizeof v);
            switch (i) {
                case 0: expected[0] |= v[2]; expected[1] |= v[3]; break;
                case 1: expected[4] = v[0] | v[2]; expected[5] = v[1] | v[3]; break;
                case 2: expected[0] = expected[1] = 0; break;
                case 3: expected[4] = expected[5] = 0; break;
                case 4: expected[0] = v[6]; break;
                case 5: case 6: expected[1] = v[6]; break;
                case 7: expected[6] = v[0]; break;
                case 8: case 9: expected[6] = v[1]; break;
                case 10: expected[5] = 0; break;
                case 11: expected[6] = v[5]; break;
                case 12: case 13: break;
                case 14: expected[5] = 0; break;
                case 15: expected[0] = v[4]; expected[1] = v[5]; break;
                default: return 2;
            }
            cases[i](v);
            if (memcmp(v, expected, sizeof v)) {
                fprintf(stderr, "case %u trial %u failed\n", i, trial);
                return 1;
            }
        }
    }
    return 0;
}
