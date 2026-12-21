# M7.1 · Binary32 FMUL followed by FADD

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon with
Xcode Command Line Tools. Optionally pass the `scalar-test-quick.o` from
[M5-quick/check.sh](../M5-quick/check.sh) to match `app::single` through RET.

The [model](src/Lib.antt) specializes [float_two](../../../compiler/backend/arm64/encode/src/float.rt)
to FMUL S1,S0,S1 followed by FADD S0,S1,S0. It projects S0 and S1 and
uses [Rattle's IEEE semantics](../../../logic/semantics/ieee/src/Arithmetic.antt)
with bit conversion after each operation. The register trace establishes
the computation of `x * y + x` with two roundings. At x = 0x3F800001 and
y = 0xBF7FFFFF, the result is 0x34000000. A fused multiply-add produces
0x33800001. Both values are checked by AnTT.

The [probe](probe.s) saves and restores FPCR and FPSR. It requires FPCR
0x02000000 for the two instructions, with nearest-even rounding, default
NaN, gradual underflow and exception traps disabled. No assumption is made
that another process starts with these controls. The checker submits both
observed register values as exact bit-pattern equalities to AnTT for
225 pairs of boundary values and 31 deterministic random pairs. Inputs
include signed zeros, subnormals, infinities, signaling and quiet NaNs.
Five negative checks challenge the opcode, operand dependency, FPCR,
fusion and signed zero.

The step model assumes IEEE operations under the specified controls.
The observation tests cover those inputs only. Other FPCR modes, status
flags, full decoding, compiler selection and general correspondence to
hardware remain open. The probe does not execute the supplied object.
