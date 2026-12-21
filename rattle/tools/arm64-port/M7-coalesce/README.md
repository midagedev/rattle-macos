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
