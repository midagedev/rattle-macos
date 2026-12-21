// SPDX-License-Identifier: Apache-2.0
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>

extern void release64(uint64_t *flag, uint64_t value);
extern uint64_t acquire64(uint64_t *flag);
extern uint32_t increment32(uint32_t *word);
extern uint32_t compare8(uint8_t *flag, uint32_t expected);

// Distinct, aligned synchronization objects. Only assembly accesses them
// while the workers are active. All payload accesses are relaxed atomics.
typedef struct {
    uint64_t ready;
    uint32_t count;
    uint8_t gate;
    _Atomic uint32_t payload[2];
    uint32_t first[2];
} Trial;

typedef struct {
    Trial *trial;
    uint32_t index;
    uint32_t value;
} Work;

static void *send(void *arg) {
    Work *work = arg;
    Trial *trial = work->trial;
    uint32_t i = work->index;
    atomic_store_explicit(&trial->payload[i], work->value, memory_order_relaxed);
    uint32_t ticket = increment32(&trial->count);
    if (ticket > 1) return arg;
    trial->first[i] = ticket;
    if (ticket == 1) {
        // This second RMW reads the first RMW's release.
        release64(&trial->ready, 1);
        if (compare8(&trial->gate, 0) != 0) return arg;
    }
    return NULL;
}

int main(void) {
    for (unsigned round = 1; round <= 128; ++round) {
        Trial t = {0};
        Work work[] = {{&t, 0, round}, {&t, 1, 1000 + round}};
        pthread_t workers[2];
        for (unsigned i = 0; i < 2; ++i)
            if (pthread_create(&workers[i], NULL, send, &work[i])) return 1;
        // Alternate the first acquire. A single trial cannot use one
        // successful acquire to justify the other.
        if (round & 1) {
            uint64_t flag;
            do { flag = acquire64(&t.ready); } while (flag == 0);
            if (flag != 1) return 5;
        } else {
            // Neither 0 nor 17 matches 255. Every comparison fails.
            uint32_t old;
            do { old = compare8(&t.gate, 255); } while (old == 0);
            if (old != 17) return 6;
        }
        for (unsigned i = 0; i < 2; ++i)
            if (atomic_load_explicit(&t.payload[i], memory_order_relaxed) != work[i].value)
                return 2;
        for (unsigned i = 0; i < 2; ++i) {
            void *error;
            if (pthread_join(workers[i], &error) || error) return 3;
        }
        if (t.first[0] + t.first[1] != 1 || t.count != 2 || t.gate != 17 || t.ready != 1)
            return 4;
    }
    puts("64 LDAR and 64 failed CASALB handoffs passed after LDADDAL");
    return 0;
}
