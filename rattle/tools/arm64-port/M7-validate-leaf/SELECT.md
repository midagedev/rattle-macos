# Unsigned minimum and maximum through a branch

Run on Apple Silicon with the native compiler and AnTT configured.

```sh
tmp=$(mktemp -d)
python3 -B select_fixture.py "$tmp"
bash ../../rattle-mac/build.sh "$tmp/crates" --prove -o "$tmp/p"
codesign --verify "$tmp/p"
"$tmp/p"
python3 -B select_test.py --native "$tmp/p"
```

Use `--self-link` instead of `--prove` and pass `--direct` to select_test.py
for an ordinary baseline build. The eight functions use unsigned 8-, 16-,
32- and 64-bit operands. Each returns the first argument if it is strictly
smaller (or larger), and otherwise the second. The 32 executable checks cover
both arms, including equality and comparisons across the sign bit.

The denotation proof follows the MIR comparison, Boolean local 3, conditional,
assignment to local 2 and common return. The independent `ordered` theorem
states the result for ordered inputs in both argument orders. On the machine
side `validateSelect` checks the whole word list and proves agreement with
the same choice function on normalized X0 and X1. CMP/CSET materializes the
condition in X17 and BFXIL/UBFM copies its low byte into X6. The baseline
spills and reloads this byte as a word, then compares it to zero. B.EQ jumps
20 bytes on false. On true the program executes NOP, loads and stores the
first argument, then jumps 12 bytes to the shared return sequence. The
interpreter stops at RET even when the shorter arm leaves unused steps.

The standalone checker verifies 40 declarations and rejects 216 mutations,
including either edge offset, exchanged inputs, altered condition, incorrect
frame reservation, wrong trap target and damaged restoration. The optional
native probe runs 392 calls with seven boundary values per operand. It places
each checked body verbatim with the same branch displacement to BRK, supplies
exactly 128 bytes of stack allowance and checks X0, X1, X6, X17, GE, FP, SP
and X27. X17 also distinguishes the right-hand path for equal inputs.

The model assumes a writable aligned stack and stable code, uses word cells
and tracks only live flags. The trap theorem handles stack shortage up to the
checked trap under the physical-space assumptions stated in `TrapsSelect`.
The standalone harness uses nm and otool for extraction. The enclosing
validator is responsible for binding the function, MIR and signed image.
