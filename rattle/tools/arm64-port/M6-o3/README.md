# M6 · ARM64 selection from O3 Mid

Run on Apple Silicon with Xcode command line tools installed.

    RATTLE_BIN=/path/to/rattle python3 -B check.py

[select.rt](select.rt) accepts the optimizer's
[Mid Func](../../../compiler/backend/codegen/optimizing/ir/mid/src/lib.rt).
It runs `mid_func::shape::fits` before indexing any runs. It requires a
single block ending in `Term::Return`, zero stack area, integer classes,
two parameter registers and one register result. Register IDs
0 through 15 get distinct homes in X0 through X15 on first definition.
The selector handles register ADD, SUB, MUL, AND, OR, XOR and three variable
shifts in both widths. W writes zero the high half. Unsupported instructions,
missing definitions and out-of-range IDs decline the whole leaf.

The harness builds the selector and its reference calculations with baseline.
[fixture.rt](fixture.rt) constructs functions with the optimizer's
[Mid builder](../../../compiler/backend/codegen/optimizing/ir/mid_func/src/build.rt),
using nonzero offsets into parameter, instruction and return tables. The
harness reuses one zero-initialized function as in the optimizer worker.
Each emitted word comes from the ARM64
encoder and passes through a literal `.long` to clang for Mach-O assembly and
linking. A C caller executes 46 leaves on 100 input pairs each, checking both
the baseline and emitted results against independent unsigned C arithmetic.
Chained leaves subtract the original second argument at full width after the
first operation. Seventeen refusal tests cover malformed runs,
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
take Mid before that point, establish the platform ABI,
then package code and relocations for the native linker. This test bypasses
those steps and the full simplification pipeline. It provides no formal proof.

## Integer conversions

Rattle integer `as` requires representability. The initial fixture passed
out-of-range inputs to `as u32`, making its baseline comparison invalid.
The reference now uses explicit truncation for low words and shift counts
and bit-preserving conversions for signed shifts. A minimal check for AND
of the low words of two maximal u64 values should print 4294967295.

    out=$(mktemp -d)
    bash ../../rattle-mac/build.sh repro.crates -o "$out/repro"
    "$out/repro"
