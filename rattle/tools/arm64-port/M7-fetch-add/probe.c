// SPDX-License-Identifier: Apache-2.0
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>

enum { per_worker = 10000, total = 2 * per_worker };
extern uint64_t fetch_increment(uint32_t *address);

static struct {
    uint32_t left, counter, right;
} state = {0x31415926, UINT32_MAX, 0x27182818};
static uint64_t tickets[total];
static unsigned char seen[total];

static void *worker(void *output) {
    uint64_t *p = output;
    for (unsigned i = 0; i < per_worker; ++i)
        p[i] = fetch_increment(&state.counter);
    return NULL;
}

int main(void) {
    if (fetch_increment(&state.counter) != UINT32_MAX || state.counter != 0) return 1;
    // Both the original fixture and an interval crossing the wrap point.
    for (unsigned round = 0; round < 2; ++round) {
        uint32_t start = round == 0 ? 0 : UINT32_MAX - 4095;
        state.counter = start;
        pthread_t peer;
        if (pthread_create(&peer, NULL, worker, tickets) != 0) return 2;
        worker(tickets + per_worker);
        if (pthread_join(peer, NULL) != 0) return 3;
        if (state.counter != start + total) return 4;
        if (state.left != 0x31415926 || state.right != 0x27182818) return 5;
        for (unsigned i = 0; i < total; ++i) {
            if (tickets[i] > UINT32_MAX) return 6;
            uint32_t slot = (uint32_t)tickets[i] - start;
            if (slot >= total || seen[slot] != round) return 7;
            ++seen[slot];
        }
    }
    puts("40001 increments, both ticket ranges and both guards passed");
    return 0;
}
