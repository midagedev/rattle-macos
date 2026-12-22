// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// Darwin's version of tests/ffi/environment/cleared.c for upstream-tests/suite.py: Darwin has no clearenv, so it drops the list as glibc's does.

#include <crt_externs.h>
#include <stdbool.h>
#include <stdlib.h>

// This may leave no list at all.
__attribute__((constructor)) static void before_main(void) { *_NSGetEnviron() = NULL; }

bool adds(void) { return false; }
