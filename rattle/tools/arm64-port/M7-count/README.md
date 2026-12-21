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

## O3 artifact

Set `M6_NATIVE_OBJECT=/path/to/native.o` to check the actual M6-native
fixture. The reader expects a thin ARM64 Mach-O object whose text starts
at zero, with app::clz32, clz64, ctz32, ctz64, swap32 and swap64. It
checks the unique contiguous one-source sequence in each symbol and
pins the argument and destination registers to X0 and X1 (or W0/W1).
AnTT checks the extracted words and composes the two ctz instructions
on symbolic registers, including the forwarding edge through register 1.
A mutation changing the CLZ source breaks this edge. The standalone run
checks a similar pair using scratch register 9.

The object reader assumes the M6-native prologue and first RET delimit the
code. These checks concern the unary operation, not the moves, ABI, stack
guard, branch targets or signed return conversion around that operation.

## Population count through V16

Run `ANTT=/path/to/antt python3 -B pop.py` for the population-count
proofs and the 512 width and register combinations assembled by clang.
To include the current M6-native oracle, pass `--object /path/to/native.o`
or set `M6_NATIVE_OBJECT`. This reader expects app::pop32, app::pop64
and app::pop_signed, using register 0 as input and 1 as output. Older
artifacts without these helpers still work with the original check.py.

[Pop.antt](src/Pop.antt) checks these four consecutive instructions.

1. FMOV S16,Wn or FMOV D16,Xn copies the low input bits and clears the
   rest of V16.
2. CNT V16.8B,V16.8B counts the set bits in each of the low eight bytes.
3. ADDV B16,V16.8B reduces the eight lane counts into a cleared scalar.
4. FMOV Xd,D16 transfers the result to the integer destination.

An induction using Rattle's `count_ones_parts` proves that the sum of
byte counts is the count of the original word. The sum fits in one byte.
The proof covers arbitrary initial integer and vector register maps,
including aliases, and preserves all registers except Xd and V16.
Twenty-one invalid witnesses exercise the register bounds, operand
fields, transfer widths and fixed CNT and ADDV forms. The companion
[M6-count](../M6-count) probe runs the selector and the actual instructions.

The stepwise model reads the source and destination fields of each word.
It constructs the packed CNT result and proves the value of every active
byte and the zero upper lanes. ADDV reads the packed bytes separately.
Its reduction leaves only the low byte. The resulting integer and vector
register maps equal the earlier fused model for all inputs. Every artifact
certificate includes this equality.

The native probe starts V16 with all bits set, records its entire 128 bits
after each instruction and checks the final integer. It exercises every
possible byte in each low lane, plus four boundary or mixed inputs, for
4,104 traces across the two widths.

The mapping from instruction classes to their local semantics remains
assumed. The check requires enabled Advanced SIMD and V16 as scratch. The object
check covers the four-word window. Surrounding ABI conversions, control
flow, the MIR lowering and the linker remain outside this theorem.
