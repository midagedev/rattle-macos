// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>

extern uint64_t move32(uint64_t bits, uint64_t *out);
extern uint64_t move64(uint64_t bits, uint64_t *out);

static int check(uint64_t x) {
    uint64_t q[2];
    if (move32(x, q) != (uint32_t)x || q[0] != (uint32_t)x || q[1]) return 1;
    if (move64(x, q) != x || q[0] != x || q[1]) return 2;
    return 0;
}

int main(void) {
    // Include signaling and quiet NaNs with distinct payloads, signed zeros,
    // infinities, subnormals and the transition to normal numbers.
    uint64_t cases[] = {
        0, 1, 0x80000000, 0x7f800000, 0xff800000, 0x007fffff, 0x00800000,
        0x7fc10203, 0xff812345, 0x8000000000000000, 0x7ff0000000000000,
        0xfff0000000000000, 0x000fffffffffffff, 0x0010000000000000,
        0x7ff8000000003141, 0xfff0000000005926, UINT64_MAX
    };
    for (unsigned i = 0; i < sizeof cases / sizeof cases[0]; i++)
        if (check(cases[i])) return 1;
    uint64_t x = 1;
    for (unsigned i = 0; i < 65536; i++) {
        x = x * UINT64_C(6364136223846793005) + 1;
        if (check(x)) return 2;
    }
    return 0;
}
