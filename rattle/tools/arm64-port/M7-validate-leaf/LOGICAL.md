# Two-register logical leaves

Run from this directory on Apple Silicon with the native compiler and AnTT configured.

```sh
tmp=$(mktemp -d)
python3 -B logical_fixture.py "$tmp"
bash ../../rattle-mac/build.sh "$tmp/crates" --prove -o "$tmp/p"
codesign --verify "$tmp/p"
"$tmp/p"
python3 -B logical.py "$tmp/p"
```

The executable checks 48 results across twelve unsigned functions. The last
command extracts the actual thunks and checks 60 declarations and 203 expected
rejections. These include an incorrect stack trap destination, wrong operand
width, missing or incorrect TST and an invalid operation tag with genuine OR
instructions.

`ValidateLeaf.Logical` accepts only the two-register baseline sequence for
8, 16, 32 or 64 bits. Tags 0, 1 and 2 mean AND, XOR and OR respectively.
`validateLogical` proves the exact result in X6, X17's normalized second
operand, preservation of X0/X1, restored SP/FP/LR, the return PC, GE and
word-cell memory for arbitrary register inputs satisfying the stated bounds.
ANDS and TST clear V, so GE depends only on bit 63 of the result.
`frameLogical` proves preservation of cells at or above the incoming SP.
`validateTrapLogical` follows the insufficient-space branch to the checked
trap, assuming enough physical stack to run the guard. As in Pair, this is a
local model with an aligned writable frame and stable code. It models only
the GE condition and the registers used here. It does not model asynchronous
faults or prove loader behavior.

The standalone harness trusts nm and otool for extraction and supplies the
expected operation from the fixture. Binding these words to signed image bytes
and an independently decoded MIR body belongs to the enclosing validator.
