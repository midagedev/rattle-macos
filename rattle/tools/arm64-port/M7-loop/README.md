# M7.2 · Counted byte loop

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon
with [generated mounts](../M7-branches/) and Xcode Command Line Tools.

For every initial byte x and limit with x ≤ limit < 255, the loop increments
x, compares the limit with the new x and repeats while limit ≥ x. The
[proof](Loop.antt) uses the [strict MIR addition](../M7-mir-step/) and
[near branch theorem](../M7-mir-edge/). At each step the MIR comparison
and ARM64 successor agree. Induction on limit − x gives exactly that many
back edges, then a fallthrough with value limit + 1 and unchanged LR.

The checker rejects swapping CMP operands, changing the exit address or
failing to advance the counter. It checks the three instruction words
in an Apple-assembled fixture and runs all 32,640 input pairs.

The loop is a hand-selected sequence. The model assumes correct operand
placement, flag semantics, valid instruction fetch and a representable
exit PC. It does not derive this sequence from an arbitrary MIR graph
or prove that the production compiler chooses it.
