// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
uint64_t ninth(uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t e,
               uint64_t f, uint64_t g, uint64_t h, uint64_t i) {
#ifdef WRONG_ARGUMENT
    return h;
#else
    return i;
#endif
}
