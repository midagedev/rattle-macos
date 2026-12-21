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
