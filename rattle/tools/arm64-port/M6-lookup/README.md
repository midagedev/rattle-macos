# Looking up a MIR rewrite by AST shape

Build the [source probe](../M6-ast/) and run
`RATTLE_BIN=/path/to/rattle python3 -B check.py /path/to/probe`.

The experiment stores two candidate rule names in a temporary JSON
index keyed by the normalized AST of the u64 examples. Renaming the
parameters in the u32 examples preserves the lookup key. The rules are
absorption of `x & (x | y)` and `x | (x & y)` into `x`. Both operands
must already be ordinary parameter values. Dropping an expression that
calls a function, traps or reads memory would require different evidence.

Every hit checks the complete typed MIR against a whitelist, including
local numbering, entry point, assignments, operand order and return.
Wrong hints, other operands, XOR, stale types, changed signatures,
extra statements and a different return must miss. The checker rebuilds
the four matched bodies, leaves four other functions unchanged and
compares the complete MIR file against freshly lowered simplified source.
On the tested compiler the file shrank from 749 to 681 bytes.

[The absorption proof](../M7-absorb/) checks the four rewrites in
Rattle's function semantics. The [experimental native selector](../M6-o3/select.rt)
matches the typed bodies directly and does not need an AST cache.

The AST lookup is an offline experiment. The small index is reloaded in the test
and discarded afterwards. It caches no proof verdicts. The comparison
checks serialization and selection, not program equivalence, machine
code performance or the correctness of the frontend.

## Native selection

Run `python3 -B native.py OLD NEW --work /fresh/directory` with
experimental native O3 compilers from immediately before and after the
selection change. The fixture compares baseline, previous O3 and new
O3 on 128 calls each. The selector checks both original MIR and the
compact form after whole-program optimization, where locals 2 and 3
are numbered in definition order. No runtime dictionary is required.

For the four matches it checks exact return instructions, a common
address for the function and its thunk, no BL or BLR, the unchanged
frame and the resolved overflow branch. Four other functions must
keep their code after normalizing that branch's checked displacement.
A local relink of the compiler with the updated selector reduced both
u64 bodies from 17 to 13 words and both u32 bodies from 19 to 13.
These counts include the frame and exit. They do not measure elapsed
time or establish a whole-program speedup.

## Offline hints from C

Run `RATTLE_BIN=/path/to/rattle python3 -B clang_hints.py /path/to/probe`
using the same AST probe as above and Apple Clang. The test parses seven
small C functions with Clang. It translates ordinary unsigned parameter
reads and bitwise expressions into the same tree rows used by the Rattle
fingerprint. It considers only functions for which Clang at `-O3` emits
a single return of the first argument. A call, a volatile read, a changed
operator, a different repeated operand and a return of the second argument
must produce no candidates.

Two C shapes suggest existing absorption rules. The local typed MIR
guard accepts four Rattle bodies across two widths and leaves four
untouched. The resulting 681 bytes match a fresh compilation of the
simplified source, down from 749 bytes. This checks a small controlled
example. It neither discovers new proofs nor measures runtime speed.
The compiler does not invoke Clang or import foreign implementations.
