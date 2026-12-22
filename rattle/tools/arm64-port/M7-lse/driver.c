// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <pthread.h>
#include <stdio.h>

typedef uint64_t (*Operation)(uint64_t *, uint64_t);
#include "cases.h"

static uint64_t expected(unsigned op, uint64_t old, uint64_t arg, uint64_t sign) {
    // Bias both values by toggling the sign bit before unsigned comparisons.
    switch (op) {
    case 1: return old & ~arg;
    case 2: return old ^ arg;
    case 3: return old | arg;
    case 4: return (old ^ sign) < (arg ^ sign) ? arg : old;
    case 5: return (old ^ sign) < (arg ^ sign) ? old : arg;
    case 6: return old < arg ? arg : old;
    case 7: return old < arg ? old : arg;
    default: return arg;
    }
}

static int sample(unsigned idx, unsigned op, unsigned width, uint64_t x, uint64_t y) {
    const uint64_t guard = UINT64_C(0xa55acafe1234abcd);
    uint64_t mask = UINT64_MAX >> (64-width);
    uint64_t old = x & mask;
    uint64_t input = (guard & ~mask) | old;
    uint64_t slot[3] = {guard, input, ~guard};
    uint64_t want = expected(op, old, y & mask, UINT64_C(1) << (width-1));
    uint64_t seen = cases[idx](&slot[1], y);
    if (seen != old || slot[1] != ((input & ~mask) | want) ||
        slot[0] != guard || slot[2] != ~guard) {
        fprintf(stderr, "mismatch case %u width %u\n", idx, width);
        return 1;
    }
    return 0;
}

enum { workers = 4, rounds = 5000, count = workers * rounds };
static uint64_t token;
static uint64_t previous[workers][rounds];
static unsigned char seen[count+1];

static void *swap(void *arg) {
    unsigned id = *(unsigned *)arg;
    for (unsigned i = 0; i < rounds; ++i)
        previous[id][i] = cases[127](&token, 1 + id*rounds + i);
    return NULL;
}

int main(void) {
    for (unsigned idx = 0; idx < 128; ++idx) {
        unsigned op = idx/16 + 1, width = 8u << ((idx/4) % 4);
        uint64_t sign = UINT64_C(1) << (width-1);
        if (width == 8) {
            for (unsigned x = 0; x < 256; ++x)
                for (unsigned y = 0; y < 256; ++y)
                    if (sample(idx, op, width, x, UINT64_C(0xabcdef1234567800) | y)) return 1;
        } else {
            uint64_t edge[] = {0, 1, 2, sign-1, sign, sign+1, UINT64_MAX-1, UINT64_MAX,
                               UINT64_C(0xa5a5a5a5a5a5a5a5), UINT64_C(0x5a5a5a5a5a5a5a5a)};
            for (unsigned i = 0; i < 10; ++i)
                for (unsigned j = 0; j < 10; ++j)
                    if (sample(idx, op, width, edge[i], edge[j])) return 2;
        }
    }

    // All sources are unique. Recover the exchange order backwards
    // from the final token and check each thread's program order.
    pthread_t threads[workers];
    unsigned ids[workers];
    for (unsigned i = 0; i < workers; ++i) {
        ids[i] = i;
        if (pthread_create(&threads[i], NULL, swap, &ids[i])) return 3;
    }
    for (unsigned i = 0; i < workers; ++i)
        if (pthread_join(threads[i], NULL)) return 4;
    unsigned remaining[workers];
    for (unsigned i = 0; i < workers; ++i) remaining[i] = rounds;
    for (unsigned n = 0; n < count; ++n) {
        if (!token || token > count || seen[token]) return 5;
        seen[token] = 1;
        unsigned worker = (token - 1) / rounds, turn = (token - 1) % rounds;
        if (turn + 1 != remaining[worker]--) return 6;
        token = previous[worker][turn];
    }
    return token == 0 ? 0 : 7;
}
