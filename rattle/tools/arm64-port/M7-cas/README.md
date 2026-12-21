# M7.4 · 64-bit acquire/release compare-and-swap

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon
with Xcode Command Line Tools. This complements [byte CAS](../M7-atomic/).

The model reads a little-endian word from [byte memory](../M7-memory/).
Both outcomes return the previous word. A successful comparison replaces
exactly one word and preserves every byte outside it. A mismatch preserves
the entire abstract memory. The flag represents the comparison performed
after CASAL by the assembly probe.

The native probe checks the actual instruction word assembled by Clang
against the model's X16, X3 and X0 fields. It tests 216 combinations of
stored, expected and replacement values, including upper-bit differences,
and checks adjacent canaries, the old word, flag and final contents.
Four negative proofs change an ordering bit, the returned word, the store
width or the failure path.

Assume a single atomic transition, aligned writable normal memory with
eight valid bytes and no address wrap, 64-bit operands and ARM LSE.
The model leaves concurrent ordering, physical write-back on failure,
instruction decoding and correspondence to the compiler emitter open.
