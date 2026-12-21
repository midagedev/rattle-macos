# M6 · Calling selected ARM64 leaves from Rattle

Run on Apple Silicon from this directory with the native compiler, AnTT
and Xcode command line tools.

    ANTT=/path/to/antt RATTLE_BIN=/path/to/rattle python3 -B check.py

[caller.rt](caller.rt) is a regular Rattle program. It calls functions in
a separate [source crate](source.rt) with runtime inputs. Rattle's internal
[register map](../../../compiler/backend/arm64/assembler/src/encode.rt)
passes these two scalar arguments in X0 and X1 and returns one word in X6.
The Darwin C ABI returns it in X0.

The harness first builds and runs the baseline program. It feeds the
same source through `rattle mir` and the [M6-o3](../M6-o3/) lowering and
selector. [main.rt](main.rt) reads the original crate object with Rattle's
object library. It replaces only the code of seven functions, retains
their declarations, keeps thunks and other definitions, and leaves
division on baseline. It checks the baseline frame and its one relocation
to the overflow routine, keeps the guard and frame setup, and emits the
selected integer instructions, conditional branches and loop back edges.
[adapter.rt](adapter.rt) turns each RET into a direct branch to a shared
exit that transfers X0 to X6, restores the frame and returns. Each old
instruction keeps its slot so internal branch distances stay valid.
The replacement requires an unshifted SUB with a 16-byte-aligned
frame size. The adapter accepts only the integer instruction forms issued
by the current selector and packer. It checks that all written registers
are X0–X17, except CMP discarding its result into ZR. Instruction forms
that use SP, ADR/ADRP, access reserved registers or fall outside this
list cause fallback. The probe tests an unaligned baseline frame and 14
invalid body instructions, including out-of-range edges and a call.

For a small independent check, run
`RATTLE_BIN=/path/to/rattle python3 -B guards.py [native.o ...]`.
It compiles only the adapter's two pure predicates with the baseline
compiler and checks all 4096 immediate frame sizes. Apple's assembler
supplies the 288 LSL, LSR and ASR immediate cases. Zero-count LSL and
LSR coincide in each width. For one register pair the test also sweeps
all 32,768 combinations of width, signedness, N, immr and imms. Only
the 286 distinct shift words, UXTB and SXTW may pass. Optional inputs are existing zero-based Mach-O objects from
M6-native. The test replays the data instructions and frame-size words
of recognized selected leaves. It never executes input objects. This
probe complements the full adapter test and does not check control flow
or the semantics of individual arithmetic operations.

The checker relinks through `rattle link` and the same Darwin shims.
The original caller and library objects are reused unchanged. A temporary
directory holds the replacement object. The checker verifies signatures,
decodes BL targets in the final executables, compares call sites, guards
and fallback instructions, and checks the X6 result transfer. It also checks each return path's branch to the
shared exit and the backward edge to the loop comparison. Each build
runs 420 selected or corresponding baseline calls and 60 division calls
against an independent integer reference. The conditional and loop tests include minimum, absolute difference,
a nested decision and countdown XOR. A negative build returns X1 in
X6 for XOR. The checker requires the corresponding wrong output.

This experiment operates on this fixed unproved crate with no static
crossings, two equal-width u32 or u64 inputs and one same-width result.
It trusts the local compiler, the pairing of the source with its baseline
object, the ABI register map and the selector. It assumes representable
intermediates for exact arithmetic. The test checks ordinary calls and
the target of the overflow branch. It does not trigger stack overflow,
prove preservation for arbitrary callers or enable O3 in the compiler.
