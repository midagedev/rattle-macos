// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <stdio.h>
typedef unsigned long long U;
#include "leaves.h"

// Pairs of direct and chained leaves, W first then X, in main.rt order.
static U reference(unsigned i, U x, U y) {
    if (i == 46) return x ^ y;
    if (i >= 36) {
        // 257 * 255, wrapping 32-bit addition, masked shift, signed right shift.
        const U expected[] = {65535, 2, 256, UINT32_MAX, 0xfedcba9876543210ULL};
        return expected[(i - 36) / 2] - y;
    }
    unsigned width = i < 18 ? 32 : 64;
    unsigned k = y % width;
    U mask = width == 32 ? UINT32_MAX : UINT64_MAX;
    U a = x & mask, b = y & mask;
    U z;
    switch ((i / 2) % 9) {
    case 0: z = a + b; break;
    case 1: z = a - b; break;
    case 2: z = a * b; break;
    case 3: z = a & b; break;
    case 4: z = a | b; break;
    case 5: z = a ^ b; break;
    case 6: z = a << k; break;
    case 7: z = a >> k; break;
    default:
        z = a >> k;
        if (a >> (width - 1)) z |= mask ^ (mask >> k);
    }
    return (z & mask) - ((i & 1) ? y : 0);
}

int run_checks(void) {
    unsigned i;
    U x, y, baseline;
    for (unsigned n = 0; n < 100 * sizeof(leaves) / sizeof(leaves[0]); ++n) {
        if (scanf("%u%llu%llu%llu", &i, &x, &y, &baseline) != 4 || i != n / 100u) return 2;
        U got = leaves[i](x, y);
        U expected = reference(i, x, y);
        if (got != expected || baseline != expected) {
            fprintf(stderr, "leaf %u (%llu,%llu) got %llu baseline %llu reference %llu\n",
                    i, x, y, got, baseline, expected);
            return 1;
        }
    }
    return 0;
}
