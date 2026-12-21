# Compare native integer results with Rust

On Apple Silicon, point RATTLE_BIN at an experimental Quick build and run
`python3 -B check.py` in this directory. Use `--backend baseline` with
the regular compiler or `--backend mir` with a build made with
`--m6-mir-arm64`. The Quick and MIR runs also check baseline.

The default seed 211226 generates 32 functions and 512 calls. Rust runs
the shared integer expressions with overflow checks enabled. Rattle checks
the resulting values in a native executable linked with Clang. On a
mismatch, rerun with the reported `--seed` and inspect the failing function.

This tests observable results for the generated inputs. A fallback count
measures diagnostics only. It cannot establish which instructions ran.

With the [experimental selector](../M6-native/), run `--backend native`.
This variant generates two-argument functions with constant shift counts.
It mixes simple bitwise operations and comparisons with generated expressions
and requires a nonzero selection report. Seed 211226 matched all 512 results
with seven reported replacements. Remaining functions may run on baseline.
