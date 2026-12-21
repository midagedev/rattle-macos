# Power-of-two factors in native Mid leaves

The retained 17-crate assembler diagnostic with five non-inlined encoders
showed `MOV X16,#16` followed by `MUL X2,X1,X16` in
[`arm64_encode::imm::half`](../../../compiler/backend/arm64/encode/src/imm.rt).
The operation computes the shift distance for a halfword. In the ordinary
17-crate build these encoders disappear into their callers before this
selector runs. The change shortens the selected body in the diagnostic
variant. It does not increase whole-function coverage.

For a literal factor 2^k the experimental
[selector](../M6-o3/select.rt) uses LSL #k at the Mid operation's width.
Either operand may be the literal. Zero, multiple set bits and powers at
or above 2^32 on a 32-bit operation keep the register form. This last
guard avoids accidentally treating a zero low word as a masked shift.

Run from `tools/arm64-port` on Apple Silicon. The first test builds only
a client against the usual content-keyed store. The second takes native
O3 compiler archives from before and after the selector change. Supply a
fresh directory for `--work` or omit it for temporary output.

```sh
RATTLE_BIN="$compiler" python3 -B M6-scale/check.py
python3 -B M6-scale/archive.py "$previous" "$current" --work "$work"
```

* The direct Mid client checks all instruction words including the return.
  It covers 192 power-of-two shifts at W and X widths, including shift
  zero and the sign bit, plus 84 fallback sequences.
* The archive test builds the same source with baseline and both native
  compilers. Each program checks 80 strict products within their defined
  range and four halfwords. Strict u32 products in the observed lowering
  use an X-width operation after zero extension. The test reads the width
  from the control MUL.
* The helper is extracted from this checkout and marked inline-never.
  Thirteen leaves must lose exactly one word each. Eight non-power products
  must keep their instructions. The comparison checks the overflow branch
  target before normalizing its displacement. A disposable object changes
  just the helper's LSL #4 to LSL #3 and must fail the halfword check.

To inspect the same helper inside the full assembler diagnostic run

```sh
python3 -B M5-quick/compare-std.py "$current" --native-o3 --keep-encoders
```

The first output line gives the directory containing `native.o`. For
compiler source ID `58b1c74de8b7055f`, the diagnostic reported two
call sites for `half`. Its native code at entry +32 was `LSL X2,X1,#4`.
