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
