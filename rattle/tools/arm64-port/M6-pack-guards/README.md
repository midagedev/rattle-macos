# Independent byte-packing checks

Inspect existing, zero-based arm64 Mach-O objects on macOS. No compiler,
linking or execution of the input is needed.

```sh
python3 -B check.py --candidate before.o
python3 -B check.py --native after.o
python3 -B check.py --candidate before.o --native after.o
```

* The candidate is the packing fixture after O3 lowering with the pack
  replacement disabled or declined for all functions. It must still
  contain the original seven bodies. Plain `--baseline` can choose
  different frames and indirect memory operations for unpacking, so it
  is unsuitable for this particular check.
* The native object must have six selected bodies. The combined check
  additionally requires the guard frames and duplicate-lane fallback
  body to agree, allowing the overflow branch to move.
* For a resolved guard the signed branch destination must equal the
  local `_overflow` trap (BRK #0). An unresolved branch must have a
  single external BR26 relocation to `_overflow` and zero addend.
  The checker rejects other relocations within the inspected code.

The candidate interpreter tracks dependencies for **each bit** of X6,
X17 and the frame. Bits 0–63 of each dependency set identify input
bits, and bit 64 marks unknown state. For the accepted operations, a
value bit is a disjunction of source bits, a zero or unknown. The
expected permutation must hold for every observed output bit. U32
unpacking also requires canonical zero upper bits. The duplicate
fixture must map byte two to byte one and fail both permutations.

Mutations exercise overflow targets, relocation names, alignment,
non-byte shifts, frame bounds, unknown state, truncation, noncanonical
unpacking and unexpected adapter instructions. This executable check
supplements the conditional M7-pack lemmas. It assumes the decoder and
modeled instruction effects, source signatures and accessible private
frame memory. It neither runs the Rattle selector nor proves that the
compiler always applies these checks.

## Review findings

The adapter's instruction-class filter allows forms beyond the four
packing shapes, including ADR, ADRP and writes to X29/X30. Its prefix
filter does not require a 16-byte frame multiple. These are hardening
opportunities for the shared adapter. The current pack selector itself
emits only MOV, REV and RET. The M7-pack object projection checks the
overflow B opcode but does not resolve its target. An altered BR26
addend can therefore leave its proof obligations unchanged. This
checker enforces the stronger conditions independently.
