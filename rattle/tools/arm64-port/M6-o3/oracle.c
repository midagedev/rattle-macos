// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <stdio.h>
typedef unsigned long long U;
#include "leaves.h"

// Pairs of direct and chained leaves, W first then X, in main.rt order.
static U reference(unsigned i, U x, U y) {
    if (i >= 176) {
        unsigned op = ((i - 176) / 16) % 3;
        U mask = i < 224 ? UINT32_MAX : UINT64_MAX;
        return (op == 0 ? x & y : op == 1 ? x | y : x ^ y) & mask;
    }
    if (i >= 128) {
        unsigned width = i < 152 ? 32 : 64;
        unsigned kind = ((i - 128) / 8) % 3, k = y % width;
        U mask = width == 32 ? UINT32_MAX : UINT64_MAX;
        x &= mask;
        if (!kind) return (x << k) & mask;
        U high = kind == 2 && (x >> (width - 1)) ? mask ^ (mask >> k) : 0;
        return (x >> k) | high;
    }
    if (i >= 72) {
        unsigned shape = (i - 72) / 7;
        U result = !(shape & 2) ? x + y : (shape & 1) ? y - x : x - y;
        return shape < 4 ? (uint32_t)result : result;
    }
    if (i == 68 || i == 69) return x <= y ? x : x ^ y;
    if (i == 70 || i == 71) {
        // Closed form of 1 XOR ... XOR y, independent of the emitted loop.
        const U prefix[] = {y, 1, y + 1, 0};
        return x ^ prefix[y % 4];
    }
    if (i == 64) return x < y ? x : y;
    if (i == 65 || i == 67) return x >= y ? x - y : y - x;
    if (i == 66) return x > y ? x : y;
    if (i >= 46) {
        // Exact source operations are tested only on representable inputs.
        switch ((i - 46) % 9) {
        case 0: return x ^ y;
        case 1: return x & y;
        case 2: return x | y;
        case 3: return x + y;
        case 4: return x - y;
        case 5: return x * y;
        case 6: return (x - y) * y + x;
        case 7: return x << y;
        default: return x >> y;
        }
    }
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
    unsigned i, orders = 0, trips = 0;
    U x, y, baseline;
    for (unsigned n = 0; n < 100 * sizeof(leaves) / sizeof(leaves[0]); ++n) {
        if (scanf("%u%llu%llu%llu", &i, &x, &y, &baseline) != 4 || i != n / 100u) return 2;
        if ((i == 66 || i == 67 || i == 69 || i == 71) &&
            (x > UINT32_MAX || y > UINT32_MAX)) return 2;
        if (i >= 176) {
            const U masks[] = {0, 0xff, 0x1000, 0x55555555, 0x80000001, 0x1234,
                               0xffffffff, 0x8000000000000001ULL};
            if (y != masks[(i - 176) % 8]) return 2;
        } else if (i >= 128) {
            const U counts[] = {0, 1, 31, 32, 33, 63, 64, 65};
            if (y != counts[(i - 128) % 8]) return 2;
        } else if (i >= 72) {
            const U literal[] = {0, 7, 4095, 4096, 4097, 0xfff000, 0x1000000};
            if (y != literal[(i - 72) % 7]) return 2;
        } else if (i >= 70) {
            if (y > 63) return 2;
            trips |= y == 0 ? 1 : y == 1 ? 2 : y == 63 ? 4 : 8;
            if (n % 100 == 99) {
                if (trips != 15) return 2;
                trips = 0;
            }
        } else if (i >= 64) {
            orders |= x < y ? 1 : x > y ? 2 : 4;
            if (n % 100 == 99) {
                if (orders != 7) return 2;
                orders = 0;
            }
        } else if (i >= 46) {
            unsigned op = (i - 46) % 9;
            unsigned width = i >= 55 ? 32 : 64;
            U max = i >= 55 ? UINT32_MAX : UINT64_MAX;
            if (x > max || y > max || (op >= 7 && y >= width)) return 2;
            if ((op == 4 || op == 6) && x < y) return 2;
            if (op == 3 && x > max - y) return 2;
            if (op == 5 && y && x > max / y) return 2;
            if (op == 6 && y && x - y > (max - x) / y) return 2;
            if (op == 7 && x > (max >> y)) return 2;
        }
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
