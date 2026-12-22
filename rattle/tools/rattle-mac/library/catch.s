; SPDX-License-Identifier: Apache-2.0
; Calls into a library with --catch-panics; see catch.c. No proof covers this.
.text
.p2align 2

; An export's stub comes here with the export in x16 and the arguments as C left them. The export
; must find sp where it was, since C's stack arguments start there. So nothing stays on the stack
; during the call: the caller's registers go to a thread-local place, and the return address with them.
.private_extern _rattle_catch_enter
_rattle_catch_enter:
  stp x29, x30, [sp, #-16]!
  mov x29, sp
  sub sp, sp, #208
  stp x0, x1, [sp]
  stp x2, x3, [sp, #16]
  stp x4, x5, [sp, #32]
  stp x6, x7, [sp, #48]
  stp x8, x16, [sp, #64]
  stp q0, q1, [sp, #80]
  stp q2, q3, [sp, #112]
  stp q4, q5, [sp, #144]
  stp q6, q7, [sp, #176]
  bl _rattle_catch_begin
  cmp x0, #1
  b.eq 2f
  mov x17, x0
  cbz x0, 1f
  add x9, x29, #16
  ldp x10, x11, [x29]
  stp x19, x20, [x0]
  stp x21, x22, [x0, #16]
  stp x23, x24, [x0, #32]
  stp x25, x26, [x0, #48]
  stp x27, x28, [x0, #64]
  stp x10, x11, [x0, #80]
  str x9, [x0, #96]
  stp d8, d9, [x0, #104]
  stp d10, d11, [x0, #120]
  stp d12, d13, [x0, #136]
  stp d14, d15, [x0, #152]
1:
  ldp x0, x1, [sp]
  ldp x2, x3, [sp, #16]
  ldp x4, x5, [sp, #32]
  ldp x6, x7, [sp, #48]
  ldp x8, x16, [sp, #64]
  ldp q0, q1, [sp, #80]
  ldp q2, q3, [sp, #112]
  ldp q4, q5, [sp, #144]
  ldp q6, q7, [sp, #176]
  mov sp, x29
  ldp x29, x30, [sp], #16
  cbz x17, 3f
  adr x30, _rattle_catch_leave
3:
  br x16
2:
  ; Refused. The caller gets zeros and has to ask rattle_catch_outcome.
  mov sp, x29
  ldp x29, x30, [sp], #16
  b _rattle_catch_zeros

; The export returns here. Its result may be in x0, x1 and d0 to d3.
.p2align 2
_rattle_catch_leave:
  sub sp, sp, #48
  stp x0, x1, [sp]
  stp d0, d1, [sp, #16]
  stp d2, d3, [sp, #32]
  bl _rattle_catch_end
  mov x30, x0
  ldp x0, x1, [sp]
  ldp d0, d1, [sp, #16]
  ldp d2, d3, [sp, #32]
  add sp, sp, #48
  ret

; rattle_catch_resume(saved): go back to the caller of the outermost export, on its stack.
.private_extern _rattle_catch_resume
.p2align 2
_rattle_catch_resume:
  ldp x19, x20, [x0]
  ldp x21, x22, [x0, #16]
  ldp x23, x24, [x0, #32]
  ldp x25, x26, [x0, #48]
  ldp x27, x28, [x0, #64]
  ldp x29, x30, [x0, #80]
  ldr x9, [x0, #96]
  ldp d8, d9, [x0, #104]
  ldp d10, d11, [x0, #120]
  ldp d12, d13, [x0, #136]
  ldp d14, d15, [x0, #152]
  mov sp, x9
_rattle_catch_zeros:
  mov x0, #0
  mov x1, #0
  movi d0, #0
  movi d1, #0
  movi d2, #0
  movi d3, #0
  ret
