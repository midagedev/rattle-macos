# M7.1 · ARM64 zero counts and reversal

Run `ANTT=/path/to/antt python3 -B check.py` on Apple Silicon with rustc
and clang installed. This suite compiles the original one-source encoder
and checks all ordinary register fields (0 through 30) at both widths.
It compares the in-place register-zero encodings with Apple clang and
executes them on zero, all ones, mixed patterns and all 64 one-bit inputs.
The 32-bit probes check zero extension even with nonzero upper bits.

AnTT checks the opcode and register field layout. Taking CLZ as the
upstream leading-zero count and RBIT as binary digit reversal, `ctz`
proves that CLZ following RBIT returns the upstream trailing-zero count,
including zero and arbitrary high input bits. The induction covers every
natural width. The leading-zero argument uses the upstream characterization
by the least number of significant bits. Negative checks alter width, source
register, field packing and the trailing-zero conclusion.

The semantics of individual instructions, source extraction, the native ABI
and toolchain are assumed. Machine.execute receives its Bits result as an
input, so this suite uses RattleLemmas directly to check that value.

For REV, the same reversal model works in radix 256. The proof relates it
to the optimizing IR's upstream swap_bytes at every size, and establishes
the 32- and 64-bit result bounds. Tests distinguish full 64-bit reversal
from reversing within each 32-bit half. This does not model REV16 or REV32.
