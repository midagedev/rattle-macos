# Unsigned comparisons returning bool

Run on Apple Silicon with the native compiler and AnTT configured.

```sh
tmp=$(mktemp -d)
python3 -B compare_fixture.py "$tmp"
bash ../../rattle-mac/build.sh "$tmp/crates" --prove -o "$tmp/p"
codesign --verify "$tmp/p"
"$tmp/p"
python3 -B compare.py --native "$tmp/p"
```

The fixture checks 144 results across 24 functions. For a direct baseline
build use `--self-link` instead of `--prove` and pass `--direct` to compare.py.
The checker discharges 120 declarations and requires 482 rejected mutations.
They include signed conditions in place of unsigned ones, inverted comparisons,
a missing byte mask, incorrect operands, mismatched widths and a displaced
trap destination. The optional native probe calls those same instructions
1,176 times with seven boundary values per operand and different upper bits
for narrow inputs. It checks X0/X1, X6/X17, GE, SP, FP and the stack limit.
It places BRK at the same displacement and allows exactly 112 bytes of stack.

The local comparison tags 0 through 5 encode EQ, NE, LT, LE, GT and GE.
`A64Dispatch.Compare.agree` uses the language's integer operators and
`run_function` to obtain a Boolean result for two in-range unsigned inputs.
`ValidateLeaf.Compare.validateCompare` proves the machine result for any
accepted word list, including input normalization, spill and reload, return
PC and restored frame. CMP establishes carry and zero for the immediately
following CSINC alias CSET. BFXIL replaces the low byte, then UBFM extracts
it. The result in both X6 and X17 is exactly 0 or 1. GE reflects signed
64-bit CMP and can differ from the unsigned comparison result.

This model tracks carry and zero only across the adjacent CMP/CSET pair.
It inherits Pair's word-cell stack and requires stable executable code and
a writable aligned frame. The short-stack theorem assumes enough physical
room for the guard and stops at the checked trap. The standalone check uses
nm and otool and trusts the chosen fixture names and operation tags. Binding
these proofs to signed image bytes and verdict MIR belongs to the enclosing
validator.
