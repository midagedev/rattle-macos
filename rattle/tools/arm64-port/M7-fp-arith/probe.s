// SPDX-License-Identifier: Apache-2.0
.text
.globl _probe
_probe:
    mrs x9, fpcr
    mrs x10, fpsr
    mov x11, #0x02000000
    msr fpcr, x11
    isb
    mrs x11, fpcr
    str x11, [x2]
    fmov s0, w0
    fmov s1, w1
    .long 0x1E210801
    .long 0x1E202820
    fmov w0, s0
    fmov w1, s1
    orr x0, x0, x1, lsl #32
    msr fpsr, x10
    msr fpcr, x9
    isb
    ret

.globl _probe64
_probe64:
    mrs x9, fpcr
    mrs x10, fpsr
    mov x11, #0x02000000
    msr fpcr, x11
    isb
    mrs x11, fpcr
    str x11, [x2]
    fmov d0, x0
    fmov d1, x1
    .long 0x1E613800
    .long 0x1E611800
    fmov x0, d0
    str d1, [x3]
    msr fpsr, x10
    msr fpcr, x9
    isb
    ret
