# M7.1 and M7.5 · ARM64 ADR and ADRP

Run on Apple Silicon with Xcode command line tools and a native compiler.

```sh
set -e
work=$(mktemp -d)
RATTLE_BIN=/path/to/rattle bash ../../rattle-mac/build.sh crates --self-link -o "$work/probe"
"$work/probe"
ANTT=/path/to/antt python3 -B check.py --linked "$work/probe"
```

Without `--linked`, the Python command runs the general AnTT and Apple
assembler checks only. The executable runs the native encoder checks.

## Coverage

* [main.rt](main.rt) calls [imm.rt](../../../compiler/backend/arm64/encode/src/imm.rt)
  and [data.rt](../../../compiler/backend/arm64/encode/src/data.rt) for all
  2,097,152 signed fields and all 32 register numbers in each instruction.
  That is 134,217,728 instruction words. It also checks the nearest rejected
  distances on both sides, signed i64 extrema, distant addresses below
  2^62 and one-byte crossings of a 4 KiB boundary in both directions.
* [Lib.antt](src/Lib.antt) proves the 21-bit split, class, mode and
  destination fields. Bits 30:29 carry the low two bits and 23:5 carry
  the high nineteen. The signed range is −1,048,576 through +1,048,575
  in bytes for ADR and in architectural 4096-byte pages for ADRP.
  ADR permits wraparound at 64 bits. For ADRP both addresses are below
  2^62 as required by the encoder. The proof masks the PC to its page,
  adds the shifted displacement modulo 2^64 and reconstructs the exact
  address with ADD's low twelve bits. It checks writeback to X0–X30 and
  discard for register 31.
* [check.py](check.py) compares 180 words with Apple's assembler.
  For the linked fixture it extracts ADR X8 naming an adapter continuation,
  the following B to `_enter`, and two ADRP/ADD pairs. The forward pair
  names `_thread_key` and the backward pair names `__mh_execute_header`.
  AnTT checks the actual words against the independently located symbols
  and computes their destination addresses. Ten general mutations and four
  linked-word corruptions must fail.

The equations follow [the instruction specification](../../../bootstrap/backend-a64/src/A64/Encoding.antt).
AnTT checks the arithmetic model and concrete word certificates. The
connection to the checkout's encoder implementation is exhaustive testing
of valid field/register combinations. The native loop does not execute
each generated instruction. The linked checks trust nm and otool, the
fixture's instruction locations and the interpretation of those words.
They exclude general symbol resolution, ASLR, instruction fetch and
whole-program execution.
