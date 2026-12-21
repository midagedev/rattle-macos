# Forwarding indexed ARM64 spills

The experimental [indexed pass](../M6-native/indexed.rt) handles 64-bit
spills just beyond the signed nine-bit range of STUR and LDUR. It requires
the guarded single-SUB frame, an aligned distance from 264 through the
allocated frame size (at most 4080), and the shared frame, control-flow
and relocation checks in [pairs.rt](../M6-native/pairs.rt).

| Input | Output |
| --- | --- |
| MOVN X17, #(distance - 1) | unchanged |
| STR X6, [X29, X17] | unchanged |
| identical MOVN | NOP |
| LDR Xd, [X29, X17] | MOV Xd, X6 for X0 and X1, NOP for X6 |

X17 retains the negative offset. The pass leaves the store, flags,
stack pointer, code size and every PC intact. It assumes ordinary private
stack memory with no faults or interleaving writes. Any direct target
or relocation in the four words blocks the rewrite. The unscaled
[forwarding pass](../M6-native/forward.rt) matches different opcodes.

Run from the arm64-port directory with a native Rattle installation.

```sh
RATTLE_BIN=/absolute/path/to/rattle python3 -B M6-indexed/check.py
```

The Rattle probe checks the complete output and idempotence for all 478
slot distances and all three destinations. It tests 57 refusals covering
overlapping relocations, branches, register and opcode changes, invalid
slots, frame-pointer writes and indirect control flow.
