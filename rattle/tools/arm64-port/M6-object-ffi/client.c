// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
extern uint64_t rattle_fee(uint64_t);
extern uint64_t split_amount(uint64_t, uint64_t);

extern int32_t adjust(int32_t);
extern uint64_t total(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t,
                      uint64_t, uint64_t, uint64_t, uint64_t);

uint64_t price_batch(uint64_t seed) {
    int32_t (*volatile callback)(int32_t) = adjust;
    uint64_t result = rattle_fee(seed);
    if (result != seed * 16 || split_amount(result, 16) != seed ||
        total(1, 2, 3, 4, 5, 6, 7, 8, 9) != 63 ||
        callback(-9) != -16 || callback(INT32_MIN + 7) != INT32_MIN)
        return 1;
    return result;
}
