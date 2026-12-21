# M7.1 · Register and bit test branches

From this directory on Apple Silicon with a working native Rattle compiler,
Rust, Z3 and the Xcode command line tools, run

```sh
work=$(mktemp -d)
bash ../../rattle-mac/build.sh crates -o "$work/probe"
"$work/probe"
python3 -B check.py
python3 -B apple.py
```

The [Rattle probe](main.rt) calls the checkout's actual
[encoders](../../../compiler/backend/arm64/encode/src/branch.rt) on every
valid combination of operand fields. It covers 67,108,864 CBZ/CBNZ
encodings and 67,108,864 TBZ/TBNZ encodings. It also checks eight invalid
distances. The Rust harness uses the same encoder modules with the crate
attributes removed. It also checks all unaligned distances inside the
ranges and selected out-of-range values. Neither loop executes the
generated branches. Apple assembly supplies a separate check of 400
words including signed extrema, a zero distance, register 31 and both
halves of the bit index.

The [bit-vector model](step.smt2) checks the range test for arbitrary
64-bit byte displacements. For accepted displacements it checks the
instruction class, register number, polarity, width or bit index, signed
offset and next PC against an independently expressed decode. The low
32 bits decide a W comparison. Register 31 reads zero. The fall-through
address is PC + 4 and the destination is relative to the current PC.
Both addresses use 64-bit wraparound. Z3 4.16.0 found no counterexample
for either family and found counterexamples for all 15 mutations.

This is a local SMT proof plus exhaustive encoder tests. It assumes the
modeled instruction semantics, a successful fetch and unchanged registers
and flags. It does not prove the harness compiler, validate the arm64
hardware model, or prove that a particular MIR branch uses the right
register and target. It is separate from the AnTT verdict.
