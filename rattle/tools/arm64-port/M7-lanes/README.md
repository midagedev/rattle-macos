# M7.1 ARM64 vector OR, zero and lane transfers

Run on Apple Silicon with Xcode command line tools. Set `RATTLE_BIN` and
`ANTT` to the absolute paths of a native compiler and AnTT.

```sh
work=$(mktemp -d)
bash ../../rattle-mac/build.sh crates --self-link -o "$work/probe" && "$work/probe"
python3 -B check.py
```

The Rattle probe checks 38,944 encodings from the actual `arm64_encode::float`
functions. It enumerates all register fields for `vector_orr`, `vector_zero`,
both directions of `move_high` and both lanes of `insert_d` and `extract_d`.

AnTT checks field recovery, per-bit OR and its 64-bit bound, preservation
of other lanes on insertion, and round trips between the general register
file and vector lanes. The high lane permits either FMOV or INS/UMOV.
XZR reads as zero and discards writes while V31 holds both lanes.

The driver extracts 16 instructions from a linked Mach-O executable with
nm and otool. For each it checks the encoding and specializes the semantics
to the actual word for arbitrary inputs, observing X1 and both halves of
V0, V1 and V31. All 43 declarations passed without holes. Each of 16 field
mutations failed a semantic check independently of word equality.
The same wrappers passed 65,536 native comparisons against C, including
aliasing, individual bits and deterministic random values.

The decoder assumes one of the checked templates. The state model uses
unsigned 64-bit patterns in each lane and general register. It assumes
SIMD access is enabled and execution completes normally. Toolchain output,
wrapper loads and stores, the ABI and hardware semantics remain trusted.
The exhaustive Rattle encoder comparison is executable evidence. The AnTT
specializations cover the 16 linked examples.
