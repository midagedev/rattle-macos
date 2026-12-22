// SPDX-License-Identifier: Apache-2.0
// Two Rattle dylibs in one process, each with its own runtime.
#include <assert.h>
#include <dlfcn.h>
#include <stdint.h>
#include <unistd.h>

int main(int argc, char **argv) {
    assert(argc == 3);
    void *libraries[2];
    for (int i = 0; i < 2; i++) {
        libraries[i] = dlopen(argv[i + 1], RTLD_NOW | RTLD_LOCAL);
        assert(libraries[i]);
        int (*start)(void) = (int (*)(void))dlsym(libraries[i], "rattle_library_init");
        assert(start && start() == 0);
    }
    uint64_t (*sum)(uint64_t) = (uint64_t (*)(uint64_t))dlsym(libraries[0], "kit_spawn_sum");
    assert(sum && sum(10) == 45);
    // The runtime's threads are still there, so the code has to be too.
    assert(dlclose(libraries[0]) == 0 && dlclose(libraries[1]) == 0);
    usleep(50000);
    assert(sum(10) == 45);
}
