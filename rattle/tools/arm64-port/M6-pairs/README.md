# Pairing private ARM64 argument spills

The unmodified 17-crate assembler retains many non-leaf functions with
an identical entry sequence. The experimental [native pass](../M6-native/pairs.rt)
selects one local instruction sequence in bodies that were declined for
whole-function replacement. Count these sites separately from selected leaves.

| Original | Replacement |
| --- | --- |
| `MOV X6, X0` | `STP X1, X0, [X29, #-32]` |
| `STUR X6, [X29, #-24]` | `MOV X6, X1` |
| `MOV X6, X1` | `NOP` |
| `STUR X6, [X29, #-32]` | `NOP` |

X1 occupies the lower address and X0 the higher one. The second move
retains the original final X6. The NOPs preserve every byte offset,
including the branch targets and relocation sites. The change removes a
move dependency and pairs two stores. No reduction in code size is implied.

Run from `tools/arm64-port` with Apple Command Line Tools.

```sh
RATTLE_BIN=/absolute/path/to/rattle python3 -B M6-pairs/check.py
```

The native Rattle probe tests both frame forms and checks the full result
against expected bytes. It rejects altered frames, wrong or overlapping
relocations, indirect dispatch and direct B, BL, B.cond, CBZ, CBNZ,
TBZ and TBNZ re-entry to every spill word and the preceding SP write.
A separate assembly harness executes the four emitted words on Apple
Silicon. It checks 25 ordered argument pairs against the original spills
and a C oracle, including X0, X1, X6, NZCV and neighboring stack sentinels.
It also detects reversed lanes and the wrong final X6.

## Assumptions

The pass relies on baseline ARM64 code and ordinary entry at the function
symbol, returning through X30. The allocated stack frame must be private,
aligned, mapped and writable. Reordering these stores would require more
analysis for observable or faulting memory. No debug trap, asynchronous
observer or interior symbol may observe or enter the replacement. The
pass checks for a unique overflow relocation in the prefix and no other
relocation there. It declines indirect branches and direct re-entry from
the remaining words. This is a tested local transformation. It does not
prove arbitrary control flow, stack safety or a performance gain.

## Unmodified assembler comparison

Use the work directory printed by `M5-quick/compare-std.py "$current"
--native-o3` with its native.o and native.log. Supply old.o from the same
17-crate compact plan and O3 options before the local passes, then run

```sh
python3 -B M6-pairs/artifact.py "$work"
```

The checker requires identical text length and symbol addresses. At each
reported entry it checks the original spill instructions, matching frame
bytes, overflow branch target and exact replacement offset. It also
requires all paired signatures to be reported and damages seven offsets
to check detection. Changes outside these prologues, including the separate
forwarding pass, are outside this comparison.

The local test compiler based on source ID `58b1c74de8b7055f` with both
passes enabled paired 44 entries at +28 bytes in the original workload.
These comprised 30 heap, 8 assembler, 4 alloc, 1 arm64_encode and 1
compact. Three complete leaves were selected separately.

## Shared body guards

Both local passes require exactly one overflow edge in the matched
prologue. In the body they accept only aligned Branch26 and AdrpAdd
relocations on matching opcodes, as emitted by the baseline assembler.
They conservatively scan all words for possible X29 changes, including
W29 writes, CASAL's expected register and memory writeback. Only a
MOV SP,X29 followed by LDP X29,X30,[SP],#16 and RET can restore X29.
Direct jumps into the restore or RET and unrecognized instruction
classes disable the optimization. This prevents accepting a synthetic
RET through a hand-written X30 that bypasses a spill. Call preservation,
valid SP movement and the absence of hidden external entries still rely
on baseline generation and the ABI.
