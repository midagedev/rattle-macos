// SPDX-License-Identifier: Apache-2.0
#include "rattle.h"
#include <assert.h>
#include <stdint.h>

extern uint64_t base_increment(uint64_t);
extern uint64_t top_twice(uint64_t);

int main(void) {
    assert(rattle_library_init() == 0);
    assert(base_increment(41) == 42);
    assert(top_twice(40) == 42);
    assert(top_twice(UINT64_MAX) == 1);
    return 0;
}
