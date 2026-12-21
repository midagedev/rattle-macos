# M7.1 · Scalar FMOV bit transfers

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon with
Xcode Command Line Tools. Optionally pass the `scalar-test-quick.o` from
[M5-quick/check.sh](../M5-quick/check.sh) to match four exact words in
`app::main` and `app::bits`. This fixture pins the current instruction offsets.

[The model](src/Lib.antt) covers [float::convert](../../../compiler/backend/arm64/encode/src/float.rt)
with FromGeneral and ToGeneral, restricted to W/S and X/D. The proof
decodes the destination, source, width, direction and opcode, then shows
the destination bank, register and contents after each transfer. A second
move reading the first result recovers every 32- or 64-bit input pattern,
including signed zeros, subnormals, infinities and all NaN payloads.
Register 31 in the general bank is excluded. All 32 SIMD registers are covered.

Clang checks 3,968 encodings. The native probe executes the four fixture
words on 17 boundary cases and 65,536 deterministic inputs per width,
checking the entire vector after the first move and X3 after the second.
The test challenges the size bit, source index, register bank and truncation.

This uses a projected bit-transfer model. It assumes the scalar write
zeroes the remaining bits. It leaves general decoding, arithmetic, FP
exceptions, compiler instruction selection and the hardware correspondence open.
