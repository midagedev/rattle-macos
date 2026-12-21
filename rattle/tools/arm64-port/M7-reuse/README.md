# Reusing a checked ARM64 arithmetic template

Run `ANTT=/path/to/antt python3 -B check.py` on Apple Silicon. Optionally
supply `--object /path/to/M6-bool/native.o` to take two seeds from the
retained O3 fixture. The driver uses Apple's assembler for fresh words.

This experiment covers the one-register, one-literal ADD/SUB arm of
[M6-o3 immediate](../M6-o3/select.rt) after lowering to Mid. The existing
selector builds fresh words. No production cache is introduced here.

A lookup may return any candidate word. The guard checks the current
width, operation and literal side against the tag and checks the encoded
opcode prefix independently. Only ADD permits a left literal. Both
current homes must be X0–X15, and the new literal must fit imm12 or
imm12 shifted by 12. Rebuild all bits 22:0, including the shift flag and
both register fields. A miss requires ordinary selection.

* `same-shape` rules out tag collisions between supported shapes.
* `sound` establishes equality with fresh encoding and width-truncated
  wrapping arithmetic for every input. It imports the immediate decoder
  and upstream RattleLemmas.Words operations. The driver checks that
  Mid's Add and Sub clauses still select those operations.
* `current-registers` proves the resulting register map for any incoming
  map, including an aliased source and destination.
* `reapply` proves that specializing a second time gives the same word as
  starting from the original template.

The object check reads app::plus and app::minus after the stack guard.
The latter uses a 64-bit SUB after a W-register input move despite a u32
source signature. The guard uses the selected Mid width. The test covers
the arithmetic word, leaving any surrounding overflow tests or narrowing
in place. It trusts node classification, the source-to-Mid translation,
register allocation, byte extraction and the target instruction model.
It makes no claim about lookup speed or reuse of arbitrary MIR regions.
