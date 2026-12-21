# M7.1 · UBFX and SBFX extracts

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon
with native Python 3.10+, Xcode Command Line Tools and rustc (edition 2021).

The checker compiles the unmodified [data.rt](../../../compiler/backend/arm64/encode/src/data.rt)
module as Rust alongside its root definitions. It removes crate attributes
and module declarations from lib.rt and includes only data. The Apple
assembler independently encodes every legal non-wrapping low bit and
width for both operations in W0 and X0. The two sets of 5,216 words must
match. Four inputs per instruction test native execution, including the
sign boundary, aliased registers and clearing the upper half for W writes.

AnTT checks the OR layout and field decoding for all legal extracts and
register numbers. For ordinary registers the projected update reads the
old source before writing the destination and preserves other registers.
The extraction semantics use division, masking and optional sign fill.
A separate lemma checks the eight-bit case at bit zero for arbitrary X
input. Sixteen concrete words from the compiled encoder enter the proof.
Mutations change the high bit, N field, source register and sign threshold.

This assumes the selected opcode prefixes and projected semantics. It
does not prove the Rust translation, all processor effects, wrapping
rotations, BFM insertion or execution using the zero register.
