// SPDX-License-Identifier: Apache-2.0
#include <assert.h>
#include <stdint.h>
#include <stdio.h>

typedef struct { uint64_t seen, ok; } Result;
extern Result attempt(uint64_t *, uint64_t, uint64_t);
extern const uint32_t cas_word, retry_word;
typedef struct { uint64_t seen, attempts; } Retry;
extern Retry increment(uint64_t *, uint64_t);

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
    unsigned retries = 0, changed = 0;
    assert(retry_word == cas_word);
    for (size_t i = 0; i < count; i++) {
        uint64_t old = values[i], word = old;
        Retry hit = increment(&word, old);
        assert(hit.attempts == 1 && hit.seen == old && word == old + 1);
        word = old;
        Retry miss = increment(&word, ~old);
        assert(miss.attempts == 2 && miss.seen == old && word == old + 1);
        retries += 2;
        for (size_t j = 0; j < count; j++) {
            if (i == j) continue;
            word = old;
            Result first = attempt(&word, ~old, ~old + 1);
            assert(!first.ok && first.seen == old && word == old);
            // Deterministic intervention between two atomic operations.
            word = values[j];
            Retry result = increment(&word, first.seen);
            assert(result.attempts == 2 && result.seen == values[j]);
            assert(word == values[j] + 1);
            changed++;
        }
    }
    printf("%08X %u %u %u\n", cas_word, runs, retries, changed);
    return 0;
}
