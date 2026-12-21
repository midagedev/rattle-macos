// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef uint64_t (*Loop)(uint64_t, uint64_t);
typedef struct {
    const char *name, *mode;
    uint64_t factor;
    Loop old, current;
} Case;
#include "cases.h"

static uint64_t reference(Case c, uint64_t n, uint64_t seed) {
    int chain = strcmp(c.mode, "chain") == 0;
    uint64_t sum = 0, last = 0;
    for (uint64_t j = 0; j < n; j++, seed += 13) {
        for (uint64_t i = 0; i < 8; i++) {
            uint64_t arg = chain ? last : i;
            if (c.factor)
                last = ((seed + arg) & 0xffffff) * c.factor;
            else
                last = ((seed + i) >> ((arg & 3) * 16)) & 65535;
            sum += last;
        }
    }
    return sum;
}

static uint64_t timed(Loop fn, uint64_t n, uint64_t seed, uint64_t *sum) {
    uint64_t start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
    *sum = fn(n, seed);
    return clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - start;
}

int main(int argc, char **argv) {
    if (argc != 3) return 1;
    uint64_t blocks = strtoull(argv[1], NULL, 10);
    int pairs = atoi(argv[2]);
    size_t count = sizeof(cases)/sizeof(cases[0]);
    for (int round = -1; round < pairs; round++) {
        for (size_t i = 0; i < count; i++) {
            Case c = cases[(i + (round+1)*5) % count];
            uint64_t seed = UINT64_C(0x9abcddef12345678) + (round+1)*8123;
            uint64_t n = round < 0 ? 4096 : blocks;
            uint64_t old, current, a, b;
            if ((round+1) % 2) {
                a = timed(c.old, n, seed, &old);
                b = timed(c.current, n, seed, &current);
            } else {
                b = timed(c.current, n, seed, &current);
                a = timed(c.old, n, seed, &old);
            }
            if (old != current || (round < 0 && old != reference(c, n, seed))) {
                fprintf(stderr, "checksum mismatch in %s %s\n", c.name, c.mode);
                return 2;
            }
            if (round >= 0) printf("%s %s %llu %llu\n", c.name, c.mode, a, b);
        }
    }
    return 0;
}
