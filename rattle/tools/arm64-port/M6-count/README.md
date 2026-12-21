# ARM64 O3 CountOnes

On Apple Silicon with Xcode command line tools, run
`RATTLE_BIN=/path/to/rattle python3 -B check.py`. The probe builds only
a small test program and its dependencies. No compiler archive is needed.

The probe compiles the [selector](../M6-o3/select.rt) and the private
guards from the [adapter](../M6-abi/adapter.rt). It exercises aliased
and distinct source and destination homes. Apple assembly must match
the emitted bytes exactly before native execution. Inputs include every
single-bit position and words with all high bits set.

As in the baseline ARM64 assembler, V16 is scratch. FMOV S16,Wn clears
the high bytes for 32-bit inputs. FMOV D16,Xn preserves all 64 bits.
CNT and ADDV then sum the eight byte counts. The maximum is 64, so
the scalar byte result fits and FMOV Xd,D16 returns the exact count.
These instructions use SIMD registers without floating-point arithmetic.

The adapter accepts these four consecutive instructions only with
X0–X15 value homes. The probe checks all 2,048 width/register combinations,
malformed groups, and forward and backward B, CBZ and CBNZ targets.
Branches can enter only at the first FMOV. Selection still depends on
the existing integer-only Mid shape and ABI checks. This test starts
from Mid and does not check source lowering or compiler archive staging.
