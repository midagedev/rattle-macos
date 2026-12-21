# M7.3 · Executable spill plan validation

Run `ANTT=/absolute/path/to/antt python3 -B check.py` here. Optionally
append the absolute path of an unstripped Darwin parity linked object
for the [native wrapper checks](../M7-darwin/).

The AnTT predicate checks stack alignment, address range, frame capacity,
register and slot bounds, and all pairs of earlier entries for collisions.
`checked` constructs a [Plan](../M7-spill-set/) from acceptance. The
`sound` theorem applies that plan's register round trip to **any** accepted
input and any selected 64-bit register value under the byte model's
assumptions. The quadratic predicate is intended for small GPR sets.

The checker extracts scalar register and slot numbers from the Darwin
[save and restore routines](../../../compiler/backend/runtime/src/macos_arm64/routines.rt).
It compares both maps and checks the seven entries with an example SP
of 4096. Seven invalid plans must compute to false and three weakened
predicates must fail the soundness construction. The optional object path
also requires agreement with the native checker's fixed layout, instruction
sequence and clobber tests.

The fixture uses a fixed runtime allocation. The extraction is a source
pattern check. It does not validate arbitrary allocator output, model SIMD
saves, or prove machine instruction effects. The foreign call must preserve
the saved bytes and the stack addressing base.
