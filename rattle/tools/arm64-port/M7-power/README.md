# ARM64 multiplication by a power of two

Run `python3 -B M7-power/proof.py` from the port directory with `ANTT`
set. Pass the [native scale fixture](../M6-scale/)'s `native.o` to bind
the claims to 12 scale leaves and the encoder's `half` helper.

The two field theorems check every ordinary register pair and every
in-range W and X shift, including zero. For the UBFM alias of LSL the
model takes the low IMMS+1 bits and inserts them at the position decoded
from IMMR. Both operand orders produce the low width bits of the product
for every input. The 13 object sites use X operations, including those
inside the strict u32 fixtures. The proof concerns the selected operation
only. It does not justify ignoring a source overflow trap, establish
that the compiler selected the right statement, or model the surrounding
instructions. Symbol lookup, section extraction and UBFM semantics are
assumptions. Negative checks perturb the opcode, registers, range and
product. Object mode also changes one claimed factor.
