# Adjacent stack forwarding on Apple Silicon

Run `ANTT=/path/to/antt python3 -B check.py`. The checker runs AnTT on
the model, then requires ten named negative controls to fail. It also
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

## Checking the 17-crate assembler

Run `ANTT=/path/to/antt python3 -B check.py --assembler DIR` with four
retained files from the same unmodified assembler build and matching layout.
Use `old.o` from before both local passes and `native.o`, its trace
`native.log` and unstripped executable `native` from after both passes.
The checker reads Mach-O and calls `nm`. It never executes the artifacts.

Every changed text word must belong to a recorded four-word prologue
packing or to a forwarding site. Packing is checked separately by byte
pattern and excluded from the theorem. For each forwarding site the
checker matches the function symbol and frame prologue, rejects direct
branch targets, symbols and text relocations overlapping either word,
and rejects non-RET indirect branches in the containing linked function.
It compares both words with the executable and reconciles per-function
counts with the compiler trace. AnTT applies `from_entry` to `certify` once per
distinct store, old load, frame size and linked replacement tuple. The
statement uses the actual replacement as an independent input.

On the retained compare56 build, 1,032 sites (844 NOP, 188 MOV) in 84
functions reduced to 856 certificates. All passed, and the additional
control flipping a bit in a linked replacement was rejected. The 44
packed prologues are outside that count.

## Frame pointer along the linked control flow

For each affected function, `frame.py` starts after the checked seven-word
prologue. It checks the failure branch targets `_overflow` and follows
both arms of every supported conditional in the body to a fixed point.
The checker rejects incoming direct branches from outside to the interior,
back edges into the prologue, unknown reachable operations, writes to
X29 or W29 and base writeback. The frame restore must follow MOV SP,X29 and immediately precede
RET. Neither the restore nor RET may be a direct branch target. Every forwarding pair must be reached. Linked changes outside
relocations are rejected throughout each affected function.

On compare56 the walk visited 60,566 instruction positions. Twelve synthetic
negative controls exercise register clobbers, writeback, frame exits,
calls and back edges. The AnTT theorem `stable` carries frame-pointer
equality across any finite path with preserving steps, including loops.
`from_entry` uses the entry SP alignment and available space to derive the
site bounds from X29 = entry SP − 16. A mutation allowing a one-byte
change per step fails.

The executable decoder and control-flow walk are trusted Python checks.
AnTT assumes their per-step preservation result. This also assumes valid
symbols, matching text placement, entry through the prologue, no hidden
indirect or exceptional transfers, nonreturning overflow and traps,
and calls that return to the next instruction with X29 preserved. The
walk does not track temporary SP changes or prove private stack ownership,
callee behavior or the semantics of the separate prologue packing pass.

When the separate indexed pass is present, this checker excludes its
exact four-word patterns after matching linked bytes and per-function
trace counts. Their semantics are outside the adjacent-load proof.
