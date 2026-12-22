// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// Darwin's version of tests/ffi/two_words/turns.c for upstream-tests/suite.py: only the feature macros differ.

// Two calls overlap, each on a stack of C's own.

#define _XOPEN_SOURCE 600  // ucontext.h requires it on Darwin
#define _DARWIN_C_SOURCE

#include <stdint.h>
#include <ucontext.h>

typedef struct {
    uint64_t first, second;
} Pair;

typedef Pair (*Callback)(uint64_t);

static ucontext_t scheduler, coroutines[2];
static char stacks[2][32768];
static Callback body;
static uint64_t total;

static void run_coroutine(int index) {
    Pair result = body(index);
    total += result.first + result.second;
}

void suspend(uint64_t index) { swapcontext(&coroutines[index], &scheduler); }

uint64_t call_on_two_coroutines(Callback callback) {
    body = callback;
    for (int index = 0; index < 2; index++) {
        getcontext(&coroutines[index]);
        coroutines[index].uc_stack = (stack_t){.ss_sp = stacks[index], .ss_size = sizeof stacks[index]};
        coroutines[index].uc_link = &scheduler;
        makecontext(&coroutines[index], (void (*)(void))run_coroutine, 1, index);
    }
    for (int turn = 0; turn < 4; turn++) swapcontext(&scheduler, &coroutines[turn % 2]);
    return total;
}
