// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// Darwin's version of tests/ffi/environment/replaced.c for upstream-tests/suite.py: Darwin has no clearenv, so it installs an empty list.

#include <crt_externs.h>
#include <stdbool.h>
#include <stdlib.h>

__attribute__((constructor)) static void before_main(void) {
    static char *none[1];
    *_NSGetEnviron() = none;
    setenv("ADDED", "2", 1);
}

bool adds(void) { return true; }
