// SPDX-License-Identifier: Apache-2.0
// Only in a dylib. The runtime's threads never end, so its code must stay
// mapped after dlclose.
#include <dlfcn.h>

__attribute__((constructor)) static void pin(void) {
    Dl_info info;
    if (dladdr((const void *)&pin, &info))
        dlopen(info.dli_fname, RTLD_LAZY | RTLD_NOLOAD | RTLD_NODELETE);
}
