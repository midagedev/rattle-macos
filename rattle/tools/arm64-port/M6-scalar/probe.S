// SPDX-License-Identifier: Apache-2.0
.text
.p2align 2
.globl _probe
_probe:
    stp x27, x30, [sp, #-16]!
    sub x27, sp, #4096
    fmov d0, x0
    fmov d1, x1
    blr x2
    fmov x0, d0
    ldp x27, x30, [sp], #16
    ret
