// SPDX-License-Identifier: Apache-2.0
// Darwin uint64_t probe(uint64_t argument, void *entry).
// Enter a checked integer-only leaf with Rattle's stack limit and return ABI.
.text
.p2align 2
.globl _probe
_probe:
    stp x27, x30, [sp, #-16]!
    sub x27, sp, #4096
    blr x1
    mov x0, x6
    ldp x27, x30, [sp], #16
    ret
