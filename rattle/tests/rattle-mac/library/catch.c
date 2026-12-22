// SPDX-License-Identifier: Apache-2.0
// Tests library.sh --catch-panics from C, with tools/python/tests/crates/panics.
//
// Each case is a child process. A trap ends it through a handler with _exit, so macOS sees an
// ordinary exit and writes no crash report.
#include "rattle.h"
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

extern uint32_t rattle_catch_call_divide(uint32_t, uint32_t);
extern uint32_t rattle_catch_call_complain(uint32_t);
extern void rattle_catch_call_give_up(void);
extern uint32_t rattle_catch_call_panic_elsewhere(void);
extern uint64_t rattle_catch_call_dig(uint64_t);
extern uint32_t rattle_catch_call_panic_with_lock(uint64_t);
extern uint32_t rattle_catch_call_take_lock(void);
extern uint64_t rattle_catch_call_rest(uint64_t);
extern uint32_t rattle_catch_call_relay(const void *, uint32_t);
extern uint32_t rattle_catch_call_relay_elsewhere(const void *, uint32_t);
extern uint32_t complain(uint32_t);
extern int rattle_catch_outcome(char *, size_t);
extern _Atomic int rattle_catch_poisoned;

enum { TRAPPED = 100 };
static char text[256];

#define CHECK(x) do { if (!(x)) { printf("line %d: %s\n", __LINE__, #x); fflush(stdout); _exit(1); } } while (0)

static void trapped(int signal) { _exit(TRAPPED + signal); }

// Calls function(argument) with a number in each register that C expects back, and gives the number of
// registers that changed.
extern uint64_t changes(uint32_t (*function)(uint32_t), uint32_t argument);
__asm__(
    ".p2align 2\n _changes:\n stp x29, x30, [sp, #-176]!\n mov x29, sp\n "
    "stp x19, x20, [sp, #16]\n stp x21, x22, [sp, #32]\n stp x23, x24, [sp, #48]\n "
    "stp x25, x26, [sp, #64]\n stp x27, x28, [sp, #80]\n stp d8, d9, [sp, #96]\n "
    "stp d10, d11, [sp, #112]\n stp d12, d13, [sp, #128]\n stp d14, d15, [sp, #144]\n "
    "mov x9, x0\n mov w0, w1\n mov x19, #19\n mov x20, #20\n mov x21, #21\n mov x22, #22\n "
    "mov x23, #23\n mov x24, #24\n mov x25, #25\n mov x26, #26\n mov x27, #27\n "
    "mov x28, #28\n fmov d8, #8.0\n fmov d9, #9.0\n fmov d10, #10.0\n fmov d11, #11.0\n "
    "fmov d12, #12.0\n fmov d13, #13.0\n fmov d14, #14.0\n fmov d15, #15.0\n blr x9\n "
    "mov x0, #0\n subs x9, x19, #19\n cinc x0, x0, ne\n subs x9, x20, #20\n "
    "cinc x0, x0, ne\n subs x9, x21, #21\n cinc x0, x0, ne\n subs x9, x22, #22\n "
    "cinc x0, x0, ne\n subs x9, x23, #23\n cinc x0, x0, ne\n subs x9, x24, #24\n "
    "cinc x0, x0, ne\n subs x9, x25, #25\n cinc x0, x0, ne\n subs x9, x26, #26\n "
    "cinc x0, x0, ne\n subs x9, x27, #27\n cinc x0, x0, ne\n subs x9, x28, #28\n "
    "cinc x0, x0, ne\n fcvtzs x10, d8\n subs x9, x10, #8\n cinc x0, x0, ne\n "
    "fcvtzs x10, d9\n subs x9, x10, #9\n cinc x0, x0, ne\n fcvtzs x10, d10\n "
    "subs x9, x10, #10\n cinc x0, x0, ne\n fcvtzs x10, d11\n subs x9, x10, #11\n "
    "cinc x0, x0, ne\n fcvtzs x10, d12\n subs x9, x10, #12\n cinc x0, x0, ne\n "
    "fcvtzs x10, d13\n subs x9, x10, #13\n cinc x0, x0, ne\n fcvtzs x10, d14\n "
    "subs x9, x10, #14\n cinc x0, x0, ne\n fcvtzs x10, d15\n subs x9, x10, #15\n "
    "cinc x0, x0, ne\n mov x10, sp\n cmp x10, x29\n cinc x0, x0, ne\n "
    "ldp x19, x20, [sp, #16]\n ldp x21, x22, [sp, #32]\n ldp x23, x24, [sp, #48]\n "
    "ldp x25, x26, [sp, #64]\n ldp x27, x28, [sp, #80]\n ldp d8, d9, [sp, #96]\n "
    "ldp d10, d11, [sp, #112]\n ldp d12, d13, [sp, #128]\n ldp d14, d15, [sp, #144]\n "
    "ldp x29, x30, [sp], #176\n ret\n ");

static void core_message(void) {
    CHECK(rattle_catch_call_divide(6, 3) == 2);
    CHECK(rattle_catch_outcome(text, sizeof text) == 0 && !*text);
    CHECK(rattle_catch_call_divide(6, 0) == 0);
    CHECK(rattle_catch_poisoned == 1);
    CHECK(rattle_catch_outcome(text, sizeof text) == 1 && strstr(text, "divide by zero"));
    CHECK(rattle_catch_outcome(text, sizeof text) == 0);
    CHECK(rattle_catch_call_divide(6, 3) == 0);
    CHECK(rattle_catch_outcome(text, sizeof text) == 2 && !*text);
}

static void registers(void) {
    CHECK(changes(rattle_catch_call_complain, 0) == 0);
    CHECK(rattle_catch_outcome(text, sizeof text) == 0);
    CHECK(changes(rattle_catch_call_complain, 41) == 0);
    CHECK(rattle_catch_outcome(text, 40) == 1 && strlen(text) == 39);
    CHECK(changes(rattle_catch_call_complain, 0) == 0);
    CHECK(rattle_catch_outcome(text, sizeof text) == 2);
}

static void *panics(void *unused) {
    (void)unused;
    CHECK(rattle_catch_call_complain(5) == 0);
    CHECK(rattle_catch_outcome(text, sizeof text) == 1 && strstr(text, "the number is 5"));
    return NULL;
}

static void *holds(void *unused) {
    (void)unused;
    CHECK(rattle_catch_call_panic_with_lock(300) == 0);
    CHECK(rattle_catch_outcome(NULL, 0) == 1);
    return NULL;
}

static void *waits(void *unused) {
    (void)unused;
    usleep(100000);
    CHECK(rattle_catch_call_take_lock() == 0);
    CHECK(rattle_catch_outcome(NULL, 0) == 3);
    return NULL;
}

static void *rests(void *unused) {
    (void)unused;
    uint64_t rested = rattle_catch_call_rest(400);
    int outcome = rattle_catch_outcome(NULL, 0);
    CHECK((outcome == 0 && rested == 400) || (outcome == 3 && rested == 0));
    return NULL;
}

// The threads that take part also end, with the library poisoned.
static void threads(void) {
    pthread_t all[4];
    void *(*const run[4])(void *) = {holds, waits, waits, rests};
    CHECK(rattle_catch_call_complain(0) == 0);
    for (int i = 0; i < 4; i++) CHECK(!pthread_create(&all[i], NULL, run[i], NULL));
    for (int i = 0; i < 4; i++) CHECK(!pthread_join(all[i], NULL));
    CHECK(rattle_catch_poisoned == 1);
}

static void one_thread(void) {
    pthread_t thread;
    CHECK(rattle_catch_call_divide(8, 2) == 4);
    CHECK(!pthread_create(&thread, NULL, panics, NULL) && !pthread_join(thread, NULL));
    CHECK(rattle_catch_call_divide(8, 2) == 0);
    CHECK(rattle_catch_outcome(NULL, 0) == 2);
}

static uint32_t gives_back(uint32_t number) { return number; }
static uint32_t calls_stub(uint32_t number) { return rattle_catch_call_complain(number) + 1; }
static uint32_t calls_export(uint32_t number) { return complain(number) + 1; }

// The callback doesn't enter Rattle, so no other frame is left when it panics.
static void after_callback(void) {
    CHECK(rattle_catch_call_relay(gives_back, 3) == 3);
    CHECK(rattle_catch_call_relay(calls_stub, 0) == 1);
    CHECK(rattle_catch_outcome(NULL, 0) == 0);
    CHECK(rattle_catch_call_relay(gives_back, 0) == 0);
    CHECK(rattle_catch_outcome(text, sizeof text) == 1 && strstr(text, "callback gave 0"));
}

static void no_message(void) {
    rattle_catch_call_give_up();
    CHECK(rattle_catch_outcome(text, sizeof text) == 1 && !*text);
}

static void nested_stub(void) { rattle_catch_call_relay(calls_stub, 9); }
static void nested_export(void) { rattle_catch_call_relay(calls_export, 9); }
static void nested_thread(void) { rattle_catch_call_relay_elsewhere(calls_stub, 9); }
static void plain_export(void) { complain(9); }
static void other_thread(void) { rattle_catch_call_panic_elsewhere(); }
static void overflows(void) { rattle_catch_call_dig(1ull << 40); }

static int check(const char *name, void (*run)(void), int trap) {
    fflush(stdout);
    pid_t child = fork();
    if (!child) {
        int quiet[] = {SIGILL, SIGTRAP, SIGSEGV, SIGBUS, SIGABRT};
        stack_t stack = {.ss_sp = malloc(1 << 16), .ss_size = 1 << 16};
        struct sigaction action = {.sa_handler = trapped, .sa_flags = SA_ONSTACK};
        sigaltstack(&stack, NULL);
        for (size_t i = 0; i < sizeof quiet / sizeof *quiet; i++) sigaction(quiet[i], &action, NULL);
        alarm(60);
        CHECK(rattle_library_init() == 0);
        run();
        exit(0);
    }
    int status;
    waitpid(child, &status, 0);
    int code = WIFEXITED(status) ? WEXITSTATUS(status) : -WTERMSIG(status);
    int good = trap ? code > TRAPPED : code == 0;
    printf("%s: %s (%d)\n", name, good ? "ok" : "FAILED", code);
    return !good;
}

int main(void) {
    int failed = check("a message from core", core_message, 0);
    failed |= check("registers", registers, 0);
    failed |= check("another thread", one_thread, 0);
    failed |= check("a held lock", threads, 0);
    failed |= check("after a callback", after_callback, 0);
    failed |= check("no message", no_message, 0);
    failed |= check("nested, by a stub", nested_stub, 1);
    failed |= check("nested, by an export", nested_export, 1);
    failed |= check("nested, on Rattle's thread", nested_thread, 1);
    failed |= check("without a stub", plain_export, 1);
    failed |= check("a panic on Rattle's thread", other_thread, 1);
    failed |= check("stack overflow", overflows, 1);
    return failed;
}
