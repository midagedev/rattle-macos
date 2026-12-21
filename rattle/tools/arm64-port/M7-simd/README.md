# M7.1 · Quick NEON EOR.16B

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon with
Xcode Command Line Tools. Optionally pass the `vectors-quick.o` produced by
[M5-quick/check.sh](../M5-quick/check.sh) to check the emitted instruction
between DUP and STR in [app::toggle](../M5-quick/vectors.rt).

[The model](src/Lib.antt) covers the two-address form used by
[quick_lanes](../M5-quick/indexed.rt). It proves packing and decoding of
all 32 × 32 register combinations. For any pair of 128-bit operands,
including the same register twice, the result fits 128 bits, each of
the 16 bytes is the exclusive OR of the corresponding input bytes and
all other vector registers retain their values.

The test checks all 1,024 encodings against clang. It executes the V0,V1
word in a native probe. Each lane sees every pair of byte values over
65,536 trials. The scalar oracle checks the result and preservation of V1.
Four mutations challenge vector width, source decoding, operand selection
and preservation of other registers.

The proof assumes the projected register step and ARM64 bit numbering.
The source check and optional object inspection are tests. General
instruction selection, memory access, DUP and hardware semantics remain open.
