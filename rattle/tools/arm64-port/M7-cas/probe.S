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

// Return the winning observation and the number of attempts.
.globl _increment
_increment:
    mov x16, x1
    mov x1, #0
Lretry:
    add x1, x1, #1
    mov x2, x16
    add x3, x16, #1
.globl _retry_word
_retry_word:
    casal x16, x3, [x0]
    cmp x16, x2
    b.ne Lretry
    mov x0, x16
    ret
