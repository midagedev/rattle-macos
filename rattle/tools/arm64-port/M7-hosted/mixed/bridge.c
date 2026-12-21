// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
uint64_t mixed(uint64_t a, uint64_t b, uint64_t c, uint64_t d,
               uint64_t e, uint64_t f, uint64_t g, uint64_t h,
               uint32_t i, uint64_t j, uint32_t k, uint32_t l) {
    return i == 0x80000001 && j == 0xfedcba9876543210 &&
           k == 0x40200100 && l == 0x098b8ccf ? 42 : 4;
}

extern uint64_t exported(uint64_t, uint64_t, uint64_t, uint64_t,
                         uint64_t, uint64_t, uint64_t, uint64_t,
                         uint32_t, uint64_t, uint32_t, uint32_t);

uint64_t callback(void) {
    return exported(1, 2, 3, 4, 5, 6, 7, 8, 0xdeadbeef, 0x9876543210abcdef,
#ifdef SWAP_OUTPUT
                    0x12345678, 0xcafebabe);
#else
                    0xcafebabe, 0x12345678);
#endif
}
