// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
uint64_t ninth(uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t e,
               uint64_t f, uint64_t g, uint64_t h, uint64_t i) {
#ifdef CHECK_ALL
    if (a != 1 || b != 2 || c != 3 || d != 4 ||
        e != 5 || f != 6 || g != 7 || h != 8) {
        return 0;
    }
#endif
#ifdef WRONG_ARGUMENT
    return h;
#else
    return i;
#endif
}
