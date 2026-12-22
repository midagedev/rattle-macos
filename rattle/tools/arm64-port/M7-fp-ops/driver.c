// SPDX-License-Identifier: Apache-2.0
#include <stdint.h>
#include <stdio.h>
typedef void (*Operation)(uint64_t *);
#include "cases.h"

int main(void) {
    uint64_t row[8];
    while (fread(row, sizeof row, 1, stdin)) {
        if (row[0] >= sizeof cases / sizeof cases[0]) return 1;
        cases[row[0]](row);
        if (fwrite(&row[4], 4*sizeof(uint64_t), 1, stdout) != 1) return 2;
    }
    return ferror(stdin) != 0;
}
