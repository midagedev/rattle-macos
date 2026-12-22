// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <stdio.h>
extern void probe(uint64_t *);
int main(void) {
    _Alignas(16) uint64_t values[512][2];
    probe(&values[0][0]);
    return fwrite(values, sizeof values, 1, stdout) != 1;
}
