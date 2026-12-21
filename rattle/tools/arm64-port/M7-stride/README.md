# Unit-stride ARM64 address calculation

On Apple Silicon with Xcode command line tools, run
`ANTT=/path/to/antt python3 -B check.py [--before OLD_MACH_O]`.

For `step_by` and `scale_index` with immediate stride one, the old instructions
are `MOVZ X17,#1; MUL X3,X3,X17; ADDS Xd,Xb,X3`. The replacement keeps
only the ADDS. The AnTT theorem decodes the operand fields of these exact
forms, for both X0 and X1 as base and destination. For every 64-bit X3,
it proves equal results in all registers except X17, equal NZCV (including
signed overflow and unsigned carry), and fall-through PC advances of 12
and 4 bytes. This also covers high-bit-set indices via low-half multiplication.

The checker instantiates the theorem with Apple's assembled words and
executes both forms with register and NZCV readback. It rejects a changed
stride, multiplier register, base, flag-setting bit, live-X17 assertion and
a source register assigned to X17. The optional old image scan requires
a linked executable so branch immediates have been relocated.

The assembler reserves X17 as OPERAND scratch. Its old value after the
sequence is one, while the new sequence preserves the incoming value.
The mapping check excludes X17 from source registers. The local
theorem requires no downstream use of X17 before redefinition. The local proof also assumes no alternate entry into the
removed sequence, correct stride selection and relocated continuation.
It models integer instruction semantics, without proving instruction fetch,
control-flow layout, the compiler transformation or the Darwin runtime.

## Concrete scratch liveness

With `--before`, the Python checker considers every aligned MOVZ/MUL
prefix in linked text, requires a covered ADDS and excludes direct jumps
into the sequence. Starting immediately after every ADDS, it decodes
a conservative subset of ARM64 words, follows both branch successors
and treats every later candidate as folded. Only full MOVN, MOVZ or
independent LDUR writes can kill X17. Unknown instructions, potential
reads, loops outside the callee and returns before a caller-side kill
are errors.

A direct BL leads to two checks. The callee must have no incoming X17
dependency on any path, including loops. The caller's continuation must
pass even if X17 survives the call. This assumes well-bracketed returns
to the instruction after BL. Nested calls and indirect transfers other
than the callee's RET X30 are unsupported. The scan is a finite check
of this executable, separate from the AnTT theorem. It assumes normal
execution with immutable text, no asynchronous register observations and
no indirect jumps from elsewhere into a folded sequence. It does not
prove termination of called functions.
