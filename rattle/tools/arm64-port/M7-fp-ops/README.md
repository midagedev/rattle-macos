# M7.1 ARM64 scalar unary and fused operations

Run from here on Apple Silicon with Xcode command line tools. Set
`RATTLE_BIN` and `ANTT` to the absolute paths of a native compiler and AnTT.

```sh
work=$(mktemp -d)
bash ../../rattle-mac/build.sh crates --self-link -o "$work/probe" && "$work/probe"
python3 -B check.py
```

The executable Rattle probe checks 24,576 `float_one` and 8,388,608
`float_three` words. It covers all register combinations in binary32 and
binary64. FCVT uses the other precision as destination. Reserved same-format
conversions are excluded.

AnTT checks field recovery, sign inversion and the operand and operation
selection of 32 linked words read by nm and otool. For arbitrary register
contents, rounding mode and abstract arithmetic unit, the fused forms
pass the specified operands to one invocation of that unit. The model
changes the sign of the first factor for FMSUB and FNMADD, and the
addend for FNMADD and FNMSUB. It distinguishes FRINTX from FRINTI and
fixed from FPCR rounding. The positive run admitted 76 declarations without
holes. All 88 independent opcode, source and sign mutations failed.

## Arithmetic evidence and limits

`ieee.py` uses integer significands and powers of two. It aligns the
unrounded product and addend before a single rounding, checks square roots
by integer squares and handles directed rounding, ties, signed zeros,
subnormals, infinities and individual NaN payloads. The cancellation test
uses (1 + ulp)(1 − ulp) − 1, whose residue disappears if the product is
rounded first. The AnTT arithmetic lemma checks the exact scaled product.

The native driver saves FPCR and FPSR and restores both after each case.
Only the rounding bits of FPCR vary. Traps, default NaN and flushing are
disabled. The test compares Q0, NZCV and FPSR across all four rounding
modes, with boundary inputs and deterministic pseudorandom samples. All
71,264 comparisons passed. Fused inputs exclude multiple simultaneous NaNs
and NaN combined with zero times infinity.

The arithmetic unit and exception behavior remain assumptions in AnTT.
The integer oracle and native checks provide sampled evidence for those
assumptions. The toolchain, wrappers and extraction are trusted. The
Rattle implementation is compared to the templates by execution.
