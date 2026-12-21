# Baseline integer narrowing on Apple Silicon

Set `RATTLE_BIN` to the native compiler, use its matching library bundle
and put Homebrew Bash on PATH. Run `python3 -B check.py` here. The test
compares 490 baseline results against independent Python calculations,
including high input bits and shifts by 31, 32 and the maximum unsigned
32-bit value. There is no output mask on the Rattle side.

[The Rattle semantics](../../../logic/semantics/README.md) require exact
integer casts. [Elaboration](../../../reference/src/Elaboration/Operations.antt)
selects truncating integer casts for the Rust dialect. In this Rattle
fixture, `u64::MAX as u32` would be out of range and therefore undefined.
The baseline code generator can leave high bits intact in such a case.
A subsequent widening cast cannot repair an invalid input.

To select the low 32 bits, first mask each operand and then cast the
representable result. The arithmetic right shift uses `cast_signed()` and
`cast_unsigned()` to reinterpret the bits. This test checks the defined
reference operations used in [M6-o3](../M6-o3/).
