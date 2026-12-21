# Adjacent stack forwarding on Apple Silicon

Run `ANTT=/path/to/antt python3 -B check.py`. The checker runs AnTT on
the model, then requires nine named negative controls to fail. It also
checks the spelling of the guards in [forward.rt](../M6-native/forward.rt)
and cross-checks the integer encodings for all 512 immediate fields and
32 store registers with X29 as base, and all 324 permitted MOV pairs.

`decode` splits mask 0xfff07fe0 into bits 31–20 and 14–5. The high
field fixes bit 22 to zero, so toggling it adds 0x400000. The theorem
derives the STUR and LDUR opcodes, X29 base, no writeback and equal
negative offsets. Given an aligned frame pointer and sufficient space,
the entire eight-byte access lies in the frame at an aligned address.

`mov_fields` checks the ORR alias with zero shift and XZR as first
operand. `forwarded` covers both this MOV and the equal-register NOP.
`equivalent` proves equality of the complete byte memory and register
file for arbitrary input states under the guards. It uses the
[little-endian round trip](../M7-memory/src/Lib.antt) for the stored
64-bit value. Both paths retain the store.

This local theorem assumes a valid, private, ordinary read/write frame
with no faults, concurrent modification or observable read side effects.
Execution enters at STUR and proceeds directly through the second word.
Instruction semantics for this subset are modeled by hand. PC advancement
by eight bytes, unchanged flags and unchanged SP are implicit. The text
checks detect drift only. Reachability, frame setup, relocation handling,
exclusion of branches into LDUR and correctness of compiler byte rewriting
remain separate obligations.
