# M7.7 · Shifted products

Run `ANTT=/absolute/path/to/antt python3 -B check.py`. To include actual
Mach-O words, pass the optimized object from the [M6 fixture](../M6/product-test.rt).
For example, from this directory with an M6-enabled compiler, run

    "$RATTLE_BIN" build --unproved --threads 2 --target aarch64-macos \
      --crate-name app --output "$TMPDIR/products.o" --library-crates core \
      core="$PWD/../../../library/core/src/lib.rt" \
      app="$PWD/../M6/product-test.rt,core" --notes </dev/null
    ANTT=/absolute/path/to/antt python3 -B check.py "$TMPDIR/products.o"

The model specializes [arith_reg](../../../compiler/backend/arm64/encode/src/data.rt)
to ADD and SUB with equal source registers, LSL and no flag update. It
proves the packed fields, decodes them and uses the [M6 arithmetic](../M6-proof/)
to show that the destination index and value agree with wrapping multiplication
by 1 ± 2^k. Registers range from 0 through 30, including aliasing destinations.
The shift is below the width, either 32 or 64. Both sources use the old state.

The optional check reads the unique matching instruction in each of five
fixture symbols. AnTT proves the exact word and its destination result
for arbitrary register values. The fixture pins register zero and the observed
instruction width. In particular, sub32 uses an X subtraction. The separate
`narrow` lemma proves its low 32 bits multiply by −7 independent of the high
input bits. The checker challenges the shift kind, shift width, source index,
subtraction wrap and narrow multiplier.

The checker trusts symbol and section extraction. It does not prove register
allocation, the surrounding sign extension, rewrite selection, control flow,
or agreement of the hardware with the projected arithmetic step.
