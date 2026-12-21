// SPDX-License-Identifier: Apache-2.0
#include <pthread.h>
#include <stdint.h>
#include <unistd.h>

extern uint64_t exported(uint64_t, uint64_t, uint64_t, uint64_t,
                         uint64_t, uint64_t, uint64_t, uint64_t,
                         uint32_t, uint64_t, uint32_t, uint32_t);

// Frame chain: observed adapter -> Rattle body -> exported adapter.
// The last frame saved the link register written by _enter's BLR X8.
__attribute__((naked)) uint64_t observed(void) {
    __asm__("ldr x9, [x29]\n"
            "ldr x9, [x9]\n"
            "ldr x0, [x9, #8]\n"
            "ret");
}

static uintptr_t sample(void) {
    uintptr_t address = exported(1, 2, 3, 4, 5, 6, 7, 8, 0xdeadbeef,
                                 0x9876543210abcdef, 0xcafebabe, 0x12345678);
    return address - (uintptr_t)&exported;
}

static void *worker(void *slot) {
    uintptr_t *samples = slot;
    samples[0] = sample();
    samples[1] = sample();
    return NULL;
}

uint64_t drive(void) {
    uintptr_t pcs[4] = {0};
    pthread_t thread;
    pcs[0] = sample();
    if (pthread_create(&thread, NULL, worker, &pcs[1]) || pthread_join(thread, NULL)) return 0;
    pcs[3] = sample();
    return write(1, pcs, sizeof(pcs)) == sizeof(pcs) ? 42 : 0;
}
