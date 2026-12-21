# M7.1 and M7.4 · Indexed memory and writeback

Run on Apple Silicon with the native Rattle compiler, AnTT and Xcode
command line tools. The exhaustive native encoder loop can take several
minutes on a busy machine.

```sh
set -e
work=$(mktemp -d)
RATTLE_BIN=/path/to/rattle bash ../../rattle-mac/build.sh crates --self-link -o "$work/probe"
"$work/probe"
ANTT=/path/to/antt python3 -B check.py
```

## Native encoder comparison

[main.rt](main.rt) calls the checkout's
[load_store_pre, load_store_post, load_store_reg and load_store_offset](../../../compiler/backend/arm64/encode/src/memory.rt)
on the 23 supported integer and SIMD access/width combinations. For each
it checks all 32 base and data register fields and all of the following.

* All 512 imm9 fields in pre-index, post-index and ordinary unscaled form.
* All 4096 imm12 fields in scaled form. The register fallback returns None.
* All 32 index fields with UXTW, LSL, SXTW and SXTX and both scale bits.

This compares 138,674,176 words, including raw field combinations that
would be constrained unpredictable to execute. Separately it checks
[offset_form](../../../compiler/backend/arm64/encode/src/imm.rt) from
−257 through +65,536 bytes for every access and both i64 extrema. A
nonnegative offset divisible by the width uses the scaled form if its
quotient fits 12 bits. The signed nine-bit form is the fallback from
−256 through +255. Anything else requires a register.

## Address and byte model

[Lib.antt](src/Lib.antt) proves the field split, selection cases, address
and final base on normal completion. Pre-index accesses the adjusted
address, post-index the old address. Both write the adjusted base.
Ordinary offsets leave the base unchanged. The model checks signed W
and X corner cases, signed loads into W or X, no clobber of bytes
outside a store, and separate destination and base updates. Generated
lemmas check negative scaled W indexes and scaled offset reconstruction
for strides 1, 2, 4, 8 and 16. Arithmetic wraps at 64 bits.

[check.py](check.py) links 414 independent Apple assembly memory
instructions and checks their words with AnTT. [driver.c](driver.c)
runs each twice, with the sign bit clear and set in every source byte.
It compares the returned base, the full destination including upper
bits, and the entire surrounding buffer. The inputs include both signed
imm9 endpoints, offsets −1 and 0, maximum scaled distances, negative
indexes, and W indexes with nonzero upper halves. A separate three-word
SP/XZR sequence stores zero with pre-index −16, loads via XZR as index,
then discards a post-index load and restores SP. Twenty-three negative
proofs challenge field values, actual words, alias restrictions, address
arithmetic, width handling and offset selection.

## Scope

Assume valid ordinary memory, successful accesses, no interference, no
address tags and the required SP alignment. Execution excludes overlapping
integer data/base writeback registers except SP and ZR, which are distinct.
The arithmetic proof takes a valid size, V and opc combination and the
corresponding byte width. It treats scalar SIMD moves as bit transfers.
The operator-to-word mapping is tested exhaustively in Rattle. The
machine interpretation and C oracle are independent local models.
There is no claim about exception paths, reserved encodings, full memory
ordering or the compiler's selection of an addressing form at a MIR site.
