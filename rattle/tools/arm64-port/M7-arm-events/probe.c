// SPDX-License-Identifier: Apache-2.0
// The harness supplies a descriptor and a worker, bypassing the generic run.
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>

typedef struct {
    void *(*worker)(void *);
    uintptr_t tag;
} Descriptor;

extern int launch(uintptr_t *, uintptr_t *, uintptr_t *, pthread_t *);
static uintptr_t payload, flag, done;
static uintptr_t words[] = {(uintptr_t)&payload, (uintptr_t)&flag, 0, 0,
                            (uintptr_t)&done, 1};

static void *check_job(void *pointer) {
    if (pointer != words) return NULL;
    uintptr_t *job = pointer;
    if (job[0] != (uintptr_t)&payload || job[1] != (uintptr_t)&flag ||
        job[2] || job[3] || job[4] != (uintptr_t)&done || job[5] != 1)
        return NULL;
    return pointer;
}

int main(void) {
    Descriptor descriptor = {check_job, 17};
    uintptr_t header[3] = {0};
    pthread_t thread;
    if (launch(&descriptor.tag, words, header, &thread)) return 1;
    void *result = NULL;
    if (pthread_join(thread, &result)) return 2;
    if (result != words || header[0] != (uintptr_t)&descriptor.tag ||
        header[1] != (uintptr_t)words || header[2] != sizeof words) return 3;
    puts("Darwin pthread_create callback received the six-word job");
    return 0;
}
