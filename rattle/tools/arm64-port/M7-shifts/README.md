# Variable shifts and rotate on Apple Silicon

Run `ANTT=/absolute/path/to/antt python3 -B check.py` here with native arm64
Python 3.10+, rustc and Apple clang.

AnTT checks the arithmetic encoding and decoding of LSLV, LSRV, ASRV and
RORV for W and X registers. For any count, masking the truncated register
to five or six bits gives the original count modulo 32 or 64. A projected
register step uses that count and preserves the other ordinary registers.
For negative two's-complement inputs, signed-floor proves ASRV stays
negative and implements floor division by 2^k. For a b-bit input v and
result y it proves the identity

    (y - 2^b) * 2^k + (v mod 2^k) = v - 2^b

with the remainder in range, moving negative terms across the equality.

The test compiles the encoder's data.rt with rustc using the definitions it
imports from lib.rt. All eight words for destination and value register 0,
count register 1, must agree with both AnTT and Apple assembler. The linked
instructions run against a Python reference for seven values, every count
through twice the register width minus one, and three large counts. AnTT
also checks 24 concrete shift results. Five mutations exercise the opcode,
count field, mask, register selection and sign fill.

The arithmetic shift and rotate formulas specify the modeled instruction
semantics. The suite assumes ordinary registers and does not prove register
31 behavior, the Rust translation, the M6 selector, or CPU conformance.
