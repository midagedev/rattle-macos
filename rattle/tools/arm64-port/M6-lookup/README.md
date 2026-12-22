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

The later BIC selection also shortens `changed`. Pass `--bic` to require
that exact 64-bit instruction and keep the remaining three control functions
unchanged. Run `python3 -B bic.py PRE_BIC CURRENT` to check both widths
independently. Use an O3 compiler from immediately before the BIC change
as the control. The test runs 384 calls per build against baseline, previous
O3 and current O3. The 32-bit body went from 19 words to 13 and the 64-bit
body from 17 to 13. All four controls retained their original instructions.
[AnTT checks the MIR and object adapter](../M7-bic/) separately.

## Offline hints from C

Run `RATTLE_BIN=/path/to/rattle python3 -B clang_hints.py /path/to/probe`
using the same AST probe as above and Apple Clang. The test parses seven
small C functions with Clang. It translates ordinary unsigned parameter
reads and bitwise expressions into the same tree rows used by the Rattle
fingerprint. The test compiles the same source to an ARM64 Mach-O
object and reads each function's complete instruction sequence using
its symbol offset in the zero-based text section. An absorption hint
requires both a bare return of the first argument in LLVM IR and exactly
one RET in the object. A call, a volatile read, a changed operator,
different repeated operands and a return of the second argument must
all fail this filter.

For `x & (x ^ y)`, Clang emits `BIC W0,W0,W1` followed by RET. The
fingerprint finds the 64-bit Rattle body. Its typed MIR must compute
BitXor then BitAnd with the expected operands and return that result.
The driver reports a possible 64-bit BIC and leaves this body unchanged.
To inspect the example independently, compile the embedded C fixture
with `clang -arch arm64 -O3 -c` and disassemble it with `otool -tvV`.

Two C shapes suggest existing absorption rules. The local typed MIR
guard accepts four Rattle bodies across two widths and leaves four
untouched. The resulting 681 bytes match a fresh compilation of the
simplified source, down from 749 bytes. This checks a small controlled
example. It neither discovers new proofs nor measures runtime speed.
The compiler does not invoke Clang or import foreign implementations.

Add `--prove` to the command above to require the local
[AnTT proofs](../M7-absorb/) and a byte-for-byte check of the candidate
MIR image. The [BIC check](../M7-bic/) also binds the original
64-bit packed function to the local proof and checks a 32-bit variant.
The original image supplied as the candidate must fail.
The driver returns success only after the positive and negative checks
finish. Clang's output is a suggestion. The proof uses Rattle's semantics.

Add `--linked` instead to include those checks and build a separate
application from the same eight function bodies with inlining disabled.
This mode requires an experimental compiler with BIC enabled.
It makes 128 calls per mode. The proof driver inspects the four selected
leaves and their call sites in the signed executable. This applies to
the fixture only. The compiler independently recognizes these patterns.
It does not consume the offline candidate file. Python still extracts
the records and machine words, and there is no general theorem relating
a C function to its Rattle counterpart.

## Finding field insertion in the original assembler

Run `RATTLE_BIN=/path/to/experimental-rattle python3 -B fields.py /path/to/probe --native`.
The test compiles the [original C reference](../../../compiler/backend/arm64/assembler/tests/ref/ref.c)
with Apple Clang at `-O3`. It indexes the [Rattle source](../../../compiler/backend/arm64/assembler/src/machine.rt)
by body offset and AST fingerprint. It lowers the four unchanged functions
and their original `reg` helper together in an isolated crate.

The matcher compares how input bits contribute to the result in the
decoded ARM64 words and typed MIR. Zero and 96 single-bit vectors give
each function a signature independent of its name. This works for the
specific constant masks, shifts, insertions and ORs handled here.
All 128 single-bit changes to the MOVZ/MOVK constants and four parameter
swaps missed. The decoder rejects unfamiliar instruction layouts.

| C symbol | Rattle body | Clang BFI count | Baseline words | Earlier O3 | O3 with BFI |
|---|---|---:|---:|---:|---:|
| machine_rmif | rmif | 1 | 40 | 27 | 17 |
| machine_cmeq_2d | compare_lanes | 2 | 58 | 55 | 55 |
| machine_sign_bits_2d | sign_lanes | 1 | 41 | 27 | 17 |
| machine_dup_2d | spread_lane | 1 | 41 | 27 | 17 |

Run `fields.py /path/to/probe --require-fold` with the newer compiler.
This checks the exact adapted instruction tail, including the BFI source,
mask, destination, literal and return path. The three-input control must
remain free of BFI. Add `--work /fresh/directory` to keep the two executables
and their objects.

Earlier O3 used compiler source `b27e14fb14a96f4b`. The new result used
`e7863489b0fc0753`. Baseline and both O3 builds each matched the decoded
reference in 396 calls. Counts run from the Rattle frame entry through
the first RET with inlining disabled on these four isolated functions.
The [BFI arithmetic proof](../M7-insert/) covers the insertion itself.
The [full field sequence check](../M7-field-pack/) proves that the two
register computations and their return adapters agree for arbitrary
inputs and all 32-bit constants. It checks the words of these three
functions in both objects and signed executables.
The shorter sequences do not establish faster execution or selection in
the full assembler.
