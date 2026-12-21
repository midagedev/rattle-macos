// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <string.h>

typedef void spill(uint64_t, uint64_t, uint64_t *);
extern spill original, paired, swapped, stale;

int main(void) {
    const uint64_t values[] = {0, 1, UINT64_MAX, 1ULL << 63, 0xfedcba9876543210};
    unsigned swap_failures = 0, scratch_failures = 0;
    for (unsigned i = 0; i < 5; i++) {
        for (unsigned j = 0; j < 5; j++) {
            uint64_t x = values[i], y = values[j], out[8];
            uint64_t want[] = {x, y, y, 0, 0x1234, y, x, 0x5678};
            original(x, y, out);
            if (memcmp(out, want, sizeof out)) return 1;
            paired(x, y, out);
            if (memcmp(out, want, sizeof out)) return 2;
            swapped(x, y, out);
            if (out[5] != y || out[6] != x) swap_failures++;
            stale(x, y, out);
            if (out[2] != y) scratch_failures++;
        }
    }
    return swap_failures == 20 && scratch_failures == 20 ? 0 : 3;
}
