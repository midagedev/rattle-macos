// SPDX-License-Identifier: Apache-2.0
#include <assert.h>
#include <stdint.h>
#include <stdio.h>

typedef struct { uint64_t seen, ok; } Result;
extern Result attempt(uint64_t *, uint64_t, uint64_t);
extern const uint32_t cas_word;

int main(void) {
    uint64_t values[] = {0, 1, UINT64_MAX, 1ULL << 63, 1ULL << 32, 0x0102030405060708ULL};
    size_t count = sizeof values / sizeof *values;
    unsigned runs = 0;
    for (size_t i = 0; i < count; i++)
    for (size_t j = 0; j < count; j++)
    for (size_t k = 0; k < count; k++) {
        uint64_t words[] = {0xAAAAAAAAAAAAAAAAULL, values[i], 0x5555555555555555ULL};
        Result result = attempt(&words[1], values[j], values[k]);
        int hit = values[i] == values[j];
        assert(result.seen == values[i] && result.ok == hit);
        assert(words[1] == (hit ? values[k] : values[i]));
        assert(words[0] == 0xAAAAAAAAAAAAAAAAULL && words[2] == 0x5555555555555555ULL);
        runs++;
    }
    printf("%08X %u\n", cas_word, runs);
    return 0;
}
