# M7.7 · Mid register copy coalescing

Run `ANTT=/path/to/antt python3 -B check.py` from this directory.
The checker compares the key [selector](../M6-o3/select.rt) fragments
with the model, checks [Lib.antt](src/Lib.antt) and rejects mutations
of both the source and proof.

Only a one-block function ending in Return attempts coalescing. A fresh
destination of an exact register Move can share the source X register.
No word is emitted. This does not apply to a W-register move that clears
the high 32 bits. Before writing an existing home the trial checks the
shared bit. A conflict discards the trial words and home table, and the
old selector tries again with the original inputs. A back edge would
require proving that the compiled header still sees the right homes.

## Proof

- `Holds` says that every assigned virtual reads its logical value.
  `Safe` requires each unmarked register to have at most one owner.
  `Free` bounds assigned homes below the next allocation index.
- `mark-copy` and `mark-write` preserve the unique-owner rule.
  `fresh-copy` leaves the index unchanged and `fresh-write` proves the
  increment for an allocated register. `sharing` rules out overwriting
  either name after a copy. `counterexamples` computes 8 instead of 7
  for each of the two unsafe writes if the guard is omitted.
- `simulate` inducts over any accepted sequence. It compares the
  physical return value with evaluation using independent virtuals.
  `same-result` proves agreement with the expanded sequence of actual
  moves when that sequence also fits. The optimized sequence can fit
  even if the expanded one exhausts the 16 registers. `fixture` checks
  two chained aliases and a later update of a separate register.
- `finish` checks the X0 return move's register fields, including the
  case where the result is already in X0.

The initial table must have distinct contiguous homes below 16 and match
the arguments in the incoming register bank. See the [parameter check](../M7-arguments/mid.py).
Rows describe successful instruction selection. A skipped Move is a
`copy` row. Every ordinary operation is a pure `calc` on up to two
already bound inputs, with constants or unary operations ignoring inputs
as needed. The proof assumes correct lowering to these rows, successful
instruction groups implementing their operation without modifying other
homes, and scratch use outside X0–X15. The comparison observes the
returned value. It does not require identical unused registers or PCs.
Source checks tie the optimization guards and retry path to the model.
They do not formally verify the selector implementation or the fallback
compiler.

## Six-argument native object check

Run `ANTT=/path/to/antt python3 -B six.py BEFORE.o AFTER.o` with the
two ARM64 Mach-O objects retained by `M6_NATIVE_OBJECT` from the
[M6-native oracle](../M6-native/oracle.py), before and after enabling
copy coalescing. It uses `nm` to locate `app::six`, reads the object
words without executing either file, checks the frame and exit and
excludes relocations in the executed instructions. The original is 23 words. The checker reports
the actual reduction. Use `--removed 5` to require an 18-word candidate
or `--removed 0` to check the unchanged control. The first native
comparison (archive 32 against 34) gave identical 23-word sequences.
That result establishes correctness for both inputs to the checker,
without demonstrating copy elimination.

[The object proof](six.antt) validates unshifted X-register ORR, EOR
and AND encodings, including MOV as ORR with XZR. It decodes register
fields from each concrete word, updates the bank and follows the final
move into X6. Each version must compute
`((x | y) & (z ^ a)) ^ (b | c)` for the incoming X0–X5. `same-six`
permits different values of every other incoming register. `result`
also bounds the output to 64 bits for u64 inputs. Eight mutations must
fail formal checks and four must fail the frame or exit checks.

This check assumes the guard succeeds, both stack accesses succeed and
the caller supplies the internal ABI arguments. Python handles symbol
lookup, byte extraction, prefix checks and the B +4 transfer to the exit.
The proof compares X6 at return. It does not prove the overflow path,
the Mach-O loader or the generated compiler itself.
