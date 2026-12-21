# ARM64 constant selection regression

On Apple Silicon with Xcode Command Line Tools, run
`python3 -B check.py /path/to/rattle-aarch64-macos` with the experimental
native O3 compiler. The test builds a small program twice, with baseline
and with `-O3 --whole-program`. Both binaries must return 42 after 15
checks covering u64, u32, i32 and a division fallback.

Apple's assembler independently encodes the expected materialization
and consuming ADD. The test compares those words at each native entry
in the object and linked executable. Mid literals occupy X16 even when
followed by an ADD on W registers. The examples include MOVN, a shifted
MOVZ, ORR from XZR, MOVN followed by MOVK, and an uncompressible constant
using all four halfwords. The fallback must retain UDIV. In disposable
copies, replacing the first literal instruction with MOVZ X16,#1 must
cause the expected wrong-result exit in each tested path.

To compare historical compilers, pass `--mode old` for the MOVZ/MOVK
selector (archive20) or `--mode guard` for the intermediate selector
whose adapter still rejected MOVN and ORR from XZR (archive21).
The latter must decline exactly five leaves and still run correctly.

The count measures literal instructions in these nine selected leaves.
It excludes entry checks, return sequences, consumer operations, alignment
and the rest of the executable. This is an unproved runtime regression.

The retained archive20 and archive22 builds selected all nine leaves.
Their literal sequences totaled 26 and 14 instructions respectively.
Archive21 selected four leaves, with eight literal instructions in those
four. All three builds passed both executions and their mutation checks.
