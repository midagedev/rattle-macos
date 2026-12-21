// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef unsigned __int128 Bits;
typedef struct {
    Bits value;
    uintptr_t base;
} Output;

typedef struct {
    void (*run)(uint8_t *, uint64_t, Output *);
    uint64_t index;
    int offset, update, bytes, sign_bits, store, vector;
} Test;

#include "cases.h"

static _Alignas(16) uint8_t buf[66560], reference[66560];

extern uint64_t stack_pair(void);

int main(void) {
    if (stack_pair() != 0) return 2;
    for (unsigned i = 0; i < sizeof(tests)/sizeof(Test); ++i) {
        const Test *t = &tests[i];
        uint8_t *base = buf + 512;
        for (unsigned sign = 0; sign < 2; ++sign) {
            for (unsigned j = 0; j < sizeof(buf); ++j)
                buf[j] = (uint8_t)((j * 53 + 29) & 127) | (sign << 7);
            memcpy(reference, buf, sizeof(buf));
            Bits seed = ((Bits)UINT64_C(0xa55a5aa5cafefeed) << 64) | UINT64_C(0xfedcba9876543210);
            Output out = {seed, 0};
            Bits want = 0;
            if (t->store) {
                memcpy(reference + 512 + t->offset, &seed, t->bytes);
                want = t->vector ? seed : (uint64_t)seed;
            } else {
                memcpy(&want, base + t->offset, t->bytes);
                if (t->sign_bits && sign)
                    want |= ((Bits)1 << t->sign_bits) - ((Bits)1 << (8 * t->bytes));
            }
            t->run(base, t->index, &out);
            if (out.base != (uintptr_t)(base + t->update) || out.value != want ||
                memcmp(buf, reference, sizeof(buf))) {
                fprintf(stderr, "case %u sign %u failed\n", i, sign);
                return 1;
            }
        }
    }
    return 0;
}
