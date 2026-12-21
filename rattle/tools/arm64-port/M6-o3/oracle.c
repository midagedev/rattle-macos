// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <stdio.h>
typedef unsigned long long U;
#include "leaves.h"

// Pairs of direct and chained leaves, W first then X, in main.rt order.
static U reference(unsigned i, U x, U y) {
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

int main(void) {
    unsigned i;
    U x, y, baseline;
    for (int n = 0; n < 3600; ++n) {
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
