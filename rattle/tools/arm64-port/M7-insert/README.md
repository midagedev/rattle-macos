# ARM64 bitfield insertion

On Apple Silicon macOS with native Python 3.10+, rustc and Apple clang, run
`ANTT=/absolute/path/to/antt python3 -B check.py` from this directory.

AnTT checks decoding of the modeled W/X BFI word for every legal position,
width and register field. It proves the arithmetic merge preserves the two
outer slices, inserts the low source bits, and fits the register width when
the old destination fits. The projected register step uses the decoded fields.
The model assumes insertion semantics and ordinary registers. It does not
derive BFM from the Arm specification, model register 31's special behavior,
or prove the compiler translation.

The checker compiles the encoder's unchanged data.rt with rustc and the root
definitions it uses. For destination 0 and source 1 it compares all 2,608
legal shapes to Apple assembler output, then executes each on six input pairs
against an independent mask calculation. Position zero uses BFXIL with source
offset zero, including the 8- and 16-bit updates in assembler/src/machine.rt.
Other BFXIL source offsets are outside this suite. Ten sampled encoder words
are also checked directly in AnTT. Five mutations must fail in the expected
proofs, covering rotation, width, source, preserved bits and the upper bound.
