// SPDX-License-Identifier: Apache-2.0
// Run in a fresh 48-byte frame. Return the input registers, scratch value,
// surrounding sentinels, both slots and NZCV changes through X2.
.text
.p2align 2
.globl ENTRY
ENTRY:
    stp x29,x30,[sp,#-16]!
    mov x29,sp
    sub sp,sp,#48
    mov x6,sp
    mov x3,#0x1234
    mov x4,#0x5678
    stur x3,[x29,#-40]
    stur x4,[x29,#-16]
    cmp x0,x1
    mrs x5,nzcv
    SPILLS
    mrs x7,nzcv
    eor x7,x7,x5
    stp x0,x1,[x2]
    stp x6,x7,[x2,#16]
    ldp x8,x9,[x29,#-40]
    ldp x10,x11,[x29,#-24]
    stp x8,x9,[x2,#32]
    stp x10,x11,[x2,#48]
    mov sp,x29
    ldp x29,x30,[sp],#16
    ret
