# M7.2 · Integer comparisons and two successors

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon with
the [bootstrap mounts](../M7-branches/) and Xcode Command Line Tools.

For two zero-extended u32 operands, `edge` relates MIR's integer GE result
to the choice made by the emitted ARM64 B.GE. The proof combines the
[comparison flags](../M7-flags/) and [near branch step](../M7-steps/).
It covers both directions within the conditional branch range. The taken
edge reaches the supplied target. The other advances four bytes modulo
2^64. Both preserve LR and the abstract payload.

The checker reverses the displacement, changes fallthrough to eight bytes
and swaps the MIR operands. Each must break the theorem. Two independent
assembly routines check offsets +12 and -12 against C for 49 operand pairs
each, including equality and values across the u32 sign bit.

[Wide.antt](src/Wide.antt) connects each of the six MIR comparisons for
u64 and i64 to its ARM64 condition. The signed proof treats all four sign
combinations, including INT64_MIN. For each match, `transfer` relates the
MIR Boolean to the PC selected by the emitted near branch. Native tests
compare both branch directions against C for 81 operand pairs per operator
and type (1,944 checks). The proof tests also reject interchanging signed
and unsigned comparisons or using the branch PC as its target.

The theorem assumes the comparison operands are already in registers and
the destination represents the right MIR block. It covers one decision.
Register allocation, insertion of extra branch slots, MIR block layout,
loop invariants and preservation of effects across blocks remain open.
