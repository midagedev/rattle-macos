// SPDX-License-Identifier: Apache-2.0

// A branch into a function: its relocation has an addend.
__asm__(".globl _f\n.p2align 2\n_f:\n mov w0, #1\n ret\n mov w0, #42\n ret\n");
__attribute__((naked)) int call_f(void) { __asm__("b _f+8"); }
