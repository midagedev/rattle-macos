// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <pthread.h>
#include "cases.h"

enum { workers = 4, rounds = 10000 };
typedef uint64_t (*operation)(uint64_t *);

typedef struct {
    operation increment;
    uint64_t *slot;
    uint64_t observed[rounds];
} Job;

static void *run(void *arg) {
    Job *job = arg;
    for (unsigned i = 0; i < rounds; ++i)
        job->observed[i] = job->increment(job->slot);
    return NULL;
}

int main(void) {
    static Job jobs[workers];
    static unsigned histogram[workers * rounds + 1];
    const uint64_t sentinel = UINT64_C(0x9abcfedc12345678);
    for (unsigned i = 0; i < 16; ++i) {
        unsigned bits = 8u << (i / 4);
        uint64_t mask = UINT64_MAX >> (64 - bits);
        _Alignas(16) uint64_t region[3] = {sentinel, sentinel | mask, sentinel};
        uint64_t *slot = region + 1;
        if (cancel[i](slot) != 1 || *slot != (sentinel | mask)) return 1;
        if (increment[i](slot) != mask || *slot != (sentinel & ~mask)) return 2;
        if (increment[i](slot) != 0 || *slot != ((sentinel & ~mask) | 1)) return 3;
        pthread_t threads[workers];
        for (unsigned j = 0; j < workers; ++j) {
            jobs[j].increment = increment[i];
            jobs[j].slot = slot;
            if (pthread_create(&threads[j], NULL, run, &jobs[j])) return 4;
        }
        for (unsigned j = 0; j < workers; ++j)
            if (pthread_join(threads[j], NULL)) return 5;
        if (*slot != ((sentinel & ~mask) | ((1 + workers * rounds) & mask))) return 6;
        if (region[0] != sentinel || region[2] != sentinel) return 7;
        // Include every old value, even when the byte counter wraps.
        for (unsigned k = 1; k <= workers * rounds; ++k) ++histogram[k & mask];
        for (unsigned j = 0; j < workers; ++j) {
            for (unsigned k = 0; k < rounds; ++k) {
                uint64_t old = jobs[j].observed[k];
                if (old > workers * rounds || !histogram[old]) return 8;
                --histogram[old];
            }
        }
    }
    return 0;
}
