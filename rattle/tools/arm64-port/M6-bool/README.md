# Direct ARM64 Boolean results in native O3

The [native O3 archive](../M6-native/) enables this at its unproved
whole-program macOS entry point. Each worker gets the policy from the
build context and passes it through private scratch to the code generator.
Nested witness scopes inherit the policy. Recycled assembler buffers
carry no mode switch. Ordinary builds keep the default policy.

When `Codegen::set` needs the complete zero-extended Boolean in Rax,
`Assembler::native_bool` asks the existing `Flags::condition` for the
condition code and emits CSET W6. The old path uses CSET W17, BFXIL
X6, X17, #0, #8 and UBFX X6, X6, #0, #8. Both resolve the flags before
emitting the result. A standalone Set still preserves the high bytes.
Labels and branch fixups use the new lengths from the start.

This requires a valid flag state and a dead X17 scratch register after
the operation. The [local proofs](../M7-bool/) describe the instruction
and flag assumptions. The staged source patch, register liveness and
whole-program layout still need independent verification.

## Regression

From `rattle/tools/arm64-port`, use a native O3 binary and optionally
the previous native O3 binary without the Boolean change. Both test
archives should use the same configuration without ARM64 Quick.

```sh
python3 -B M6-bool/check.py "$RATTLE_BIN" --control "$OLD_BIN"
python3 -B M6-native/packing.py "$RATTLE_BIN"
python3 -B M5-quick/compare-std.py "$RATTLE_BIN" --native-o3
```

The first program checks equality, inequality and all signed and
unsigned ordering predicates at six input pairs each. It inspects
the instruction words, runs the linked result and inverts EQ in a
copy that must fail. Five other leaves exercise immediate ADD, SUB,
LSL, LSR and ASR through the native adapter. The optional comparison
checks that ordinary baseline and dev objects remain byte-identical.

Use the directories printed by two runs of the assembler comparison
to compare the previous and current objects. The script checks the
ordinary baseline objects byte for byte. For native O3 it counts the
exact old three-word sequences and the direct CSET W6 instructions
per condition. Counts are static and do not measure speed.

```sh
python3 -B M6-bool/compare.py "$OLD_COMPARISON" "$NEW_COMPARISON"
python3 -B M6-native/byte_calls.py "$NEW_COMPARISON/native.o"
```

## Checked archive

Compiler source ID `08b3c254d5a0cdf5` came from a temporary archive
of `5df4b680c` plus the two enable scripts in this change. It included
the immediate shift selector from `6b8ef522e` and the adapter checks
from `823edcf83`. The comparison used source ID `ab9400afc2779b91`
as the previous native compiler. Both builds disabled ARM64 Quick.

The small test had 75 direct CSET W6 sites. The original triple remained
at `rattle_compare` in the runtime. The four X17 dependency mutations
in [scratch.py](../M7-bool/scratch.py) were rejected. Ordinary baseline
and dev object files each matched their previous version byte for byte.
