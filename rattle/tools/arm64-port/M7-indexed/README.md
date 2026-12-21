# Indexed ARM64 spill forwarding

[The local pass](../M6-indexed) substitutes NOP and either NOP or a
register move for a second MOVN and a load. The first MOVN and STR stay
in place. The four instructions neither update NZCV nor write SP.

[Lib.antt](src/Lib.antt) models MOVN as a 64-bit complement and computes
the effective address modulo 2⁶⁴. The address theorem proves that the
access is aligned and inside the allocated frame. The second MOVN is
idempotent. The byte-level store/load round trip and the register move
theorem then give equality of the full byte and register maps, including
X17. The proof uses the [frame stability lemma](../M7-forward) and
[Darwin memory model](../M7-memory).

Run from the arm64-port directory with ANTT set to the checker executable.

```sh
python3 -B M7-indexed/check.py
python3 -B M7-indexed/check.py --assembler "$work" --control "$control/native.o"
```

The first command proves the general result and one example, then rejects
17 malformed witnesses. The second also reads native.log, native.o and the
linked native executable. The default control is old.o in the same directory.
Use a control with the same layout and indexed forwarding disabled. Other
local passes are checked separately. The script compares symbols and
relocation coverage, rejects branch targets in the window and uses the
M7-forward frame walk to check X29 preservation on reachable paths. Every
logged site must match. Identical frame sizes and instruction tuples share
one certificate because the four words are PC independent.

The unmodified 17-crate assembler yielded 2,584 linked sites in 65 functions
and 2,363 distinct tuples. Both a control with the earlier local passes and
one without them gave the same results.

The scope is ordinary private stack memory without faults or intervening
writes. Successful frame setup and ABI-compliant returning calls are
assumptions. Mach-O extraction, control-flow classification, the mapping
from instruction fields to their modeled semantics and AnTT native natural
arithmetic remain trusted. The check does not certify unrelated code changes.
