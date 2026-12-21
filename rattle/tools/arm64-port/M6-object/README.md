# Differential test for separate ARM64 O3 objects

Run on Apple Silicon with an experimental compiler supporting per-crate
`object -O3`. The default checks the original three-instruction comparison
result. Use the flag for the native single-instruction Boolean path.

```sh
python3 -B M6-object/check.py /path/to/older/compiler
python3 -B M6-object/check.py /path/to/new/compiler --direct-bool
```

The harness builds two local crates in a temporary directory. A tiny
library fixture named `std` declares the same wrapping multiplication
intrinsic as core. This keeps the test independent of an installed standard
library. The caller checks 265 results against Python-generated constants.
It exercises 31 helpers, including all ten integer conditions from
[M6-bool](../M6-bool), absorption and near misses from
[M6-lookup](../M6-lookup), and signed and unsigned wrapping products at
32 and 64 bits. Signed minima use a representable subtraction.

Each configuration links two separately compiled Rattle objects into
Mach-O and runs the program with Darwin shims. The combinations are
baseline throughout, optimized library with baseline caller and optimized
throughout. The trace must select 21 integer helpers and report result-type
fallback for the ten comparisons. Those ten can still use a direct CSET
when enabled. The new path must report exactly 21 selected and 10 locally
rewritten bodies after any retries. Baseline must retain its original Boolean sequence.

Checks inspect the actual arithmetic, return extension and comparison
instructions. An i32 caller can discard the high 32 bits, so typed execution
alone would miss a zero-extended return in place of SXTW. Thirteen separate
temporary copies of the optimized Mach-O object invert one condition at a
time, return the wrong absorption operand, use a wrong shift or narrow
SXTW to SXTH. Each must exit with the corresponding failing helper's code.
Use `--work NEW_DIRECTORY` to retain the generated inputs, logs and objects.
