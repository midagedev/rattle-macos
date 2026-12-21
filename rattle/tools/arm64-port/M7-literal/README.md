# M7.1 · ARM64 literal loads

Run on Apple Silicon with a native Rattle compiler, AnTT and Xcode
command line tools.

```sh
set -e
work=$(mktemp -d)
RATTLE_BIN=/path/to/rattle bash ../../rattle-mac/build.sh crates --self-link -o "$work/probe"
"$work/probe"
ANTT=/path/to/antt python3 -B check.py
```

[main.rt](main.rt) calls the checkout's
[load_literal](../../../compiler/backend/arm64/encode/src/memory.rt)
on 524,288 immediate fields, all 32 register numbers and the six
supported kinds. That covers 100,663,296 valid words. It checks
[branch19](../../../compiler/backend/arm64/encode/src/imm.rt) on all
aligned and unaligned byte distances in the signed 21-bit interval,
the first aligned outliers and extreme i64 values.

[Lib.antt](src/Lib.antt) proves the class, V, opc, Rt and imm19 fields.
The signed word displacement is multiplied by four and added to the
instruction's own address modulo 2^64. The reachable endpoints are
−1,048,576 and +1,048,572 bytes. The little-endian byte model distinguishes
the six effects.

| Kind | Bytes | Result |
| --- | ---: | --- |
| W | 4 | Zero-extended in X |
| X | 8 | Full X |
| Sw | 4 | Sign-extended in X |
| S | 4 | Low 32 bits in V |
| D | 8 | Low 64 bits in V |
| Q | 16 | Full V |

The register model checks that other registers and the other bank are
unchanged. Register number 31 discards integer results and names V31 for
SIMD. In particular, a discarded result still requires readable memory.

[check.py](check.py) compares 210 boundary words with Apple assembly.
It also links and executes 24 small Apple assembly probes covering all
six kinds, forward and backward references, and registers 3 and 31.
The registers are seeded with ones so that stale upper bits are visible.
The C driver compares both 64-bit halves, including positive and negative
LDRSW results. AnTT checks the linked words, PC-relative targets and
loads from the bytes extracted at the literal addresses. Thirteen
negative checks cover the field split, scale, PC bias, bounds, alignment,
sign, width, register semantics and a shifted literal address.

This models a successful access to stable, valid memory. It excludes
exceptions, permissions, races and architectural fetch. The proof checks
the local model and linked examples. The native encoder connection is an
exhaustive field test. The linked examples use Apple assembly independently
of Rattle code generation. They do not establish that a frontend emits
these instructions.
