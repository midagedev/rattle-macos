# M7.1 ARM64 floating-point comparisons and conditional selection

Run from here on Apple Silicon with Xcode command line tools and absolute
paths in `RATTLE_BIN` and `ANTT`.

```sh
work=$(mktemp -d)
bash ../../rattle-mac/build.sh crates --self-link -o "$work/probe" && "$work/probe"
python3 -B check.py
```

The Rattle probe exercises `float_compare` on 8,192 inputs, including the
ignored Rm field for comparisons with zero. It checks all 1,048,576 words
from `float_select` for binary32 and binary64, including AL and NV.

The execution test links 40 assembly wrappers. Each saves FPCR and FPSR,
sets both to zero, supplies NZCV and records the resulting Q0, NZCV and
FPSR. The test then restores the saved floating-point environment.
With traps and flush-to-zero disabled, FCMP raises invalid for signaling
NaNs and FCMPE for either kind of NaN. Unordered gives NZCV = 0011.
In particular LT accepts unordered and MI rejects it. FCSEL preserves
the selected bits, including signaling NaN payloads, without raising
invalid. Both AL and NV choose the first source.

AnTT checks register, precision, condition and mode fields and the 40 linked
instruction words from nm and otool. A sign-magnitude comparison model
checks all 2,592 pairs in the comparison matrix against Python's numeric
ordering and a raw-bit NaN classifier. A separate condition model checks
all 16 NZCV inputs per FCSEL with arbitrary symbolic operands. The native
test uses 18 patterns per operand, including both zeros, both signs of
subnormals, infinities, quiet and signaling NaNs. It checks 168,480
results. The positive run admitted 3,156 declarations without holes. All
48 changes of condition, signaling or zero mode failed semantic checks.

The model assumes valid IEEE binary32 or binary64 bit patterns, ordinary
nontrapping execution and the stated FPCR. The comparison matrix samples
the operand space. The register wrappers, hardware behavior, toolchain and
extraction remain trusted. The Rattle implementation is tested separately
against the same templates.
