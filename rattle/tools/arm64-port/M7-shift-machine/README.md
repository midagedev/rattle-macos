# M7.1 · Machine-level ARM64 shifts

Run `ANTT=/path/to/antt python3 -B check.py` from this directory on
Apple Silicon with the standard bootstrap mounts, clang and rustc.

The checker extracts the ARM64 assembler helpers and uses the unmodified
encoder module. It checks all 48 register shift sequences, including
the SP scratch path (encoding only). For all 15 ordinary destinations it
passes the actual 64-bit words to AnTT against upstream Machine.execute.
The register correspondence comes from M7-refinement and ARM64 bit
semantics and count masking from M7-shifts.

The arithmetic proof relates sign filling to complement, logical shift,
complement, using quotient bounds for the complement of a word. All counts
including multiples of 64 are covered. The count source is always X3
(RCX), including shifting RCX by itself.

Machine.execute marks the arithmetic flags unknown after each shift, even
for a masked zero count. The assembler records the same conservative mode.
The native probes separately check that the ARM64 variable shifts leave
physical NZCV unchanged, including the self-alias case. The abstract
projection does not authorize reusing those flags. The checker assumes the
instruction semantics and ABI and trusts the extraction and dispatch checks.

## Immediate forms and RORX

For the three bitfield aliases and RORX we check every u8 count on every
register, including the SP scratch moves. AnTT proves the register and
flag result for all counts on ordinary registers and instantiates eight
boundary counts per opcode using actual words for RDI. Python checks the
opcode class and mask before using alias semantics. The EXTR proof checks
both register inputs are the same and derives the rotation from a quotient
and remainder decomposition. It handles a zero effective count separately.

The native probes run all immediate bytes on RDI with six input words.
Unlike ordinary shifts, RORX preserves the incoming abstract flags and the
assembler's flag mode. Physical NZCV is checked for every test.

## Carry across a rotate

`append-rotate` extends any M7-refinement PathResult by an ordinary-register
rotation while preserving register bounds, the physical carry bit and the
direct or inverted interpretation of Below. Its result may feed the existing
ADC/SBB continuation theorem. The checker also rejects claims that choose
the wrong polarity or retain known Below after an ordinary shift. The
alias field theorem checks the UBFM/SBFM class, rotation and mask, including
the LSL-by-zero encoding.

Additional native probes execute ADDS, the actual RORX word and ADC with
a zero second operand for all byte counts and 36 pairs of input words.
The surrounding instructions in this hardware probe come from clang.
