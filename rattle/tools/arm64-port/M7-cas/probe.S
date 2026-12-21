// SPDX-License-Identifier: Apache-2.0
.text
.globl _attempt
_attempt:
    mov x16, x1
    mov x3, x2
.globl _cas_word
_cas_word:
    casal x16, x3, [x0]
    cmp x16, x1
    cset x1, eq
    mov x0, x16
    ret
