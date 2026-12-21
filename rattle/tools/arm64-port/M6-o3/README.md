# M6 · ARM64 selection from O3 Mid

Run on Apple Silicon with Xcode command line tools installed.

    RATTLE_BIN=/path/to/rattle python3 -B check.py

[select.rt](select.rt) accepts a straight-line slice of the optimizer's
[Mid instructions](../../../compiler/backend/codegen/optimizing/ir/mid/src/lib.rt).
The caller supplies two integer parameters and one integer result. Register IDs
0 through 15 get distinct homes in X0 through X15 on first definition.
The selector handles register ADD, SUB, MUL, AND, OR, XOR and three variable
shifts in both widths. W writes zero the high half. Unsupported instructions,
missing definitions and out-of-range IDs decline the whole leaf.

The harness builds the selector and its reference calculations with baseline.
It constructs Mid fixtures directly. Each emitted word comes from the ARM64
encoder and passes through a literal `.long` to clang for Mach-O assembly and
linking. A C caller executes 36 leaves on 100 input pairs each, checking both
the baseline and emitted results against independent unsigned C arithmetic.
Chained leaves subtract the original second argument at full width after the
first operation. Seven refusal tests run before emission.

This opt-in experiment leaves the compiler unchanged. The normal
[O3 pipeline](../../../compiler/backend/codegen/optimizing/pipeline/src/lib.rt)
runs through x86 selection and allocation. An ARM64 integration needs to
take Mid before that point, check the graph, register classes and ABI,
then package code and relocations for the native linker. This test bypasses
those steps and the optimization passes. It provides no formal proof.

## Baseline discrepancy

The matrix explicitly masks the baseline W result to 32 bits. With compiler
SHA-256 prefix `4017de8aedfd8262`, a direct cast after bitwise AND leaked
high bits. To test the unmasked cast independently, run from this directory
with RATTLE_BIN exported.

    out=$(mktemp -d)
    bash ../../rattle-mac/build.sh repro.crates -o "$out/repro"
    "$out/repro"

The expected result is 4294967295. The affected compiler prints
18446744073709551615 and fails the assertion.
