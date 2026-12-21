# M6 · ARM64 selection from O3 Mid

Run on Apple Silicon with Xcode command line tools installed.

    ANTT=/path/to/antt RATTLE_BIN=/path/to/rattle python3 -B check.py

The harness reuses the bootstrap table listings if available. Otherwise
it generates them with AnTT in the temporary build directory. Set
`M6_O3_OBJECT` to an output file to retain the checked Mach-O object.

## From source to ARM64

Leaf 46 starts in [source.rt](source.rt). The checker calls `rattle mir`
for arm64 macOS and reads the single named function with the
[M7 envelope reader](../M7-mir-step/boundary.py). [lower.rt](lower.rt)
checks the item ID and uses `PackedFunction::decode`, layout calculation,
the optimizer's [MIR lowering](../../../compiler/backend/codegen/optimizing/lowering/src/function.rt)
and [graph loader](../../../compiler/backend/codegen/optimizing/passes/src/load.rt).
It accepts this two-u64 to u64 fixture without a generic wrapper or table
steps. The selector follows the graph's jumps in execution order. This
fixture has three blocks, two full-width zero extensions, XOR and a move.

The same source is a module of the baseline host. Changing only the MIR
input from XOR to OR must cause the self-linked executable to disagree
with both baseline and C at (1, 1). The original must pass all cases.
The checker trusts the local compiler, MIR version and limits. It checks
the envelope structure and checksums and does no semantic MIR validation.

## Supported Mid

[select.rt](select.rt) accepts the optimizer's
[Mid Func](../../../compiler/backend/codegen/optimizing/ir/mid/src/lib.rt).
It runs `mid_func::shape::fits` before indexing any runs. It requires a
straight-line chain of up to 64 blocks ending in `Term::Return`, zero
stack area, integer classes, two parameter registers and one register
result. Up to 16 distinct assigned virtuals with IDs below 64 receive
homes in X0 through X15.
The selector handles register ADD, SUB, MUL, AND, OR, XOR and three variable
shifts in both widths. W writes zero the high half. Unsupported instructions,
missing definitions and out-of-range IDs decline the whole leaf.

The harness builds the selector and its reference calculations with baseline.
[fixture.rt](fixture.rt) constructs the other 46 functions with the optimizer's
[Mid builder](../../../compiler/backend/codegen/optimizing/ir/mid_func/src/build.rt),
using nonzero offsets into parameter, instruction and return tables. The
harness reuses one zero-initialized function as in the optimizer worker.

## Mach-O object and native link

[writer.rt](writer.rt) packages each leaf as an `object::Code` with an
exported C name. The compiler's [Mach-O linker](../../../compiler/backend/link/src/lib.rt)
writes the relocatable object. Its required `Runtime::Start` supplies
`_main` and tail-branches to the C caller through a `Branch26` relocation.
The checker verifies the relocation and compares the bytes at all 47
exported leaf symbols with the selector's output.

Clang compiles the C caller. The same two objects go through both the
system linker and Rattle's own executable writer. The checker verifies
each code signature and runs both binaries. For each executable the C
caller runs 47 leaves on 100 input pairs each, checking both
the baseline and emitted results against independent unsigned C arithmetic.
Chained leaves subtract the original second argument at full width after the
first operation. Twenty refusal tests cover malformed runs,
unsupported block shapes, register classes and operand errors.

## Constant folding

The selector runs O3's [integer evaluator](../../../compiler/backend/codegen/optimizing/passes/simplify/src/values/eval.rt)
directly on Mid binary operations with two literal operands. It replaces
each with an immediate move before selection. MOVZ and MOVK materialize the
result. For comparison, the same function with folding disabled loads both
literals into X16 and X17 and executes the original operation. The experiment
does no propagation between rows.

The harness checks the following instruction counts including return and
executes both versions against the same references.

| Mid operation | Before | Folded |
| --- | ---: | ---: |
| 64-bit multiply | 6 | 4 |
| Wrapping 32-bit add | 7 | 4 |
| 64-bit left shift by 72 | 6 | 4 |
| Signed 32-bit right shift | 7 | 5 |
| 64-bit XOR with all bits set | 12 | 7 |

This opt-in experiment leaves the compiler unchanged. The normal
[O3 pipeline](../../../compiler/backend/codegen/optimizing/pipeline/src/lib.rt)
runs through x86 selection and allocation. An ARM64 integration needs to
route optimized Mid into selection before that point and establish the
platform ABI for general functions. The experiment bypasses the full
simplification pipeline and directly maps two scalar arguments and one
result onto Darwin registers. It provides no formal proof.

## Integer conversions

Rattle integer `as` requires representability. The initial fixture passed
out-of-range inputs to `as u32`, making its baseline comparison invalid.
The reference now uses explicit truncation for low words and shift counts
and bit-preserving conversions for signed shifts. A minimal check for AND
of the low words of two maximal u64 values should print 4294967295.

    out=$(mktemp -d)
    bash ../../rattle-mac/build.sh repro.crates -o "$out/repro"
    "$out/repro"
