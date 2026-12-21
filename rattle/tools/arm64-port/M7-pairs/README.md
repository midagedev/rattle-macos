# Proving paired entry spills

Run from `tools/arm64-port` with the AnTT checker in `ANTT` or on PATH.
The optional assembler path is the [M6-pairs comparison](../M6-pairs/README.md)
directory with old.o, native.o, native.log and the linked native executable.

```sh
python3 -B M7-pairs/check.py
python3 -B M7-pairs/check.py --assembler "$work"
```

The general proof uses the little-endian byte stores from
[DarwinMemory](../M7-memory/src/Lib.antt) and register updates from
[Forward](../M7-forward/src/Lib.antt). It covers the two MOV/STUR spills
and their STP/MOV/NOP/NOP replacement.

* `reorder` proves that stores to disjoint byte ranges commute. It lifts
  a one-byte exchange to stores of arbitrary lengths.
* `pair-fields` decodes X1, X0, FP and the scaled negative offset.
  `lane-order` recovers the exact 64-bit values at FP−32 and FP−24
  respectively. `outside` preserves every byte outside those two slots.
* `equivalent` proves equality of the complete byte and register maps,
  SP, NZCV and next PC. `visible` specifies X6 = X1 and preserves every
  other register. `continuation` allows any natural-valued observer of
  that final state.
* `certify` requires the exact original and replacement instruction words
  and checks frame room and alignment. The optional driver instantiates
  one theorem per linked code site, leaving input memory, registers and
  flags universal. It compares object symbols, relocation positions,
  branch targets and linked prologue bytes before invoking AnTT.

On the unmodified 17-crate comparison, 17 general declarations and
44 linked certificates passed with no holes. The driver rejects 16 false
claims including swapped lanes, stale scratch and changed flags or PC.
The underlying object checker also rejects seven corruptions.

This is a local proof for uninterrupted execution of the four instructions
in a valid private frame. It assumes ordinary ARM64 instruction semantics,
non-faulting stack storage, no interior or asynchronous entry and no
observation of intermediate stores. The frame setup, code extraction,
linking and absence of other control-flow entries are outside the theorem.
The independent [native tests](../M6-pairs/) exercise both sequences on
Apple Silicon. The checker uses AnTT's native natural-number extension.
