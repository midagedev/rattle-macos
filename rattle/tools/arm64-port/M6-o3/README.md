# M6 · ARM64 selection from O3 Mid

Run on Apple Silicon with Xcode command line tools installed.

    ANTT=/path/to/antt RATTLE_BIN=/path/to/rattle python3 -B check.py

The harness reuses the bootstrap table listings if available. Otherwise
it generates them with AnTT in the temporary build directory. Set
`M6_O3_OBJECT` to an output file to retain the checked Mach-O object.

## From source to ARM64

Leaves 46 through 71 start in [source.rt](source.rt). The checker calls `rattle mir`
for arm64 macOS and reads each named function with the
[M7 envelope reader](../M7-mir-step/boundary.py). [lower.rt](lower.rt)
checks the item ID and uses `PackedFunction::decode`, layout calculation,
the optimizer's [MIR lowering](../../../compiler/backend/codegen/optimizing/lowering/src/function.rt)
and [graph loader](../../../compiler/backend/codegen/optimizing/passes/src/load.rt).
The selector follows the graph's jumps in execution order. It accepts
functions without wrappers or table steps, with two arguments and one
result of the same unsigned type. Leaves 46–54 use u64 and 55–63 use u32.
Both groups cover XOR, AND, OR, addition, subtraction, multiplication,
`(x - y) * y + x` and both logical shifts. The C caller uses typed u32
prototypes for the narrower group. Four additional source functions test
refusal of a unary signature, mixed widths, three levels of branches and division.

Leaves 64–67 compute an unsigned minimum, maximum or absolute difference.
Each path through the split compiles with an independent copy of the
register assignment. The selector emits the common prefix once and
duplicates the join's suffix in each arm. It compares W or X values,
materializes the condition with CSET, extracts the low byte and branches
over the first arm with CBNZ. The checker decodes each branch target
and requires two complete returns. The C caller checks that the inputs
exercise less than, equal and greater than for every conditional leaf.
Removing one arm's result definition, adding a cycle or changing the
zero test to an unsupported immediate must make selection decline.

Leaves 68 and 69 compile a second decision inside the first one's false
arm, with three return paths. Leaves 70 and 71 count down while XORing
the remaining count into the accumulator. The C caller checks them against
the closed form for XOR of 1 through n and requires zero, one, several and
63 iterations. The checker verifies that the final B jumps back to the
comparison, after the argument extensions on the W path. The native runs
have a timeout. Negative tests remove the only return, redirect the back
edge to an unconditional block and replace the decrement with a rotate.

Exact arithmetic uses bounded inputs. The C caller checks that each
intermediate fits and each shift count is in range before calling a leaf.
Mid's `AssumeFits` and `AssumeIs` are moves on that domain. The selector
makes no guarantee for out-of-domain inputs. Unsigned 64-bit comparisons
use CMP and CSET. Word-sized argument zero extensions use a W move.

The same source is a module of the baseline host. Changing only the MIR
input of leaf 46 from XOR to OR must cause the self-linked executable to disagree
with both baseline and C at (1, 1). The original must pass all cases.
The checker trusts the local compiler, MIR version and limits. It checks
the envelope structure and checksums and does no semantic MIR validation.

## Supported Mid

[select.rt](select.rt) accepts the optimizer's
[Mid Func](../../../compiler/backend/codegen/optimizing/ir/mid/src/lib.rt).
It runs `mid_func::shape::fits` before indexing any runs. It accepts up
to 64 blocks and 4096 instruction rows with up to two nested conditional
splits. It follows direct jumps and permits back edges to an earlier
conditional block on the same path. Registers already assigned at that
block retain their homes. At least one return must be reachable. This
does not prove termination. It requires zero stack area, integer classes
and one to six integer parameter registers. Up to 16 distinct assigned virtuals per path
with IDs below 64 receive homes in X0 through X15.
The selector handles register ADD, SUB, MUL, AND, OR, XOR and three variable
shifts in both widths. A literal on either side can use scratch X16.
It also accepts NOT, sign extension from 32 bits, byte swaps with REV,
leading zeros with CLZ and trailing zeros with RBIT followed by CLZ.
The sequence handles zero at both widths. Comparisons can be signed or
unsigned. [M6-native](../M6-native/) exercises these
forms through the compiler. W writes zero the high half. Unsupported instructions,
missing definitions and out-of-range IDs decline the whole leaf.

The harness builds the selector and its reference calculations with baseline.
[fixture.rt](fixture.rt) constructs the other 46 functions with the optimizer's
[Mid builder](../../../compiler/backend/codegen/optimizing/ir/mid_func/src/build.rt),
using nonzero offsets into parameter, instruction and return tables. The
harness reuses one zero-initialized function as in the optimizer worker.

## Mach-O object and native link

[writer.rt](writer.rt) packages each leaf as an `object::Code` with an
exported C name. The compiler's [Mach-O linker](../../../compiler/backend/link/src/lib.rt)
writes the relocatable object. Its required `Runtime::Start` supplies
`_main` and tail-branches to the C caller through a `Branch26` relocation.
The checker verifies the relocation and compares the bytes at all 272
exported leaf symbols with the selector's output.

Clang compiles the C caller. The same two objects go through both the
system linker and Rattle's own executable writer. The checker verifies
each code signature and runs both binaries. For each executable the C
caller runs 272 leaves on 100 input pairs each, checking both
the baseline and emitted results against independent unsigned C arithmetic.
Chained leaves subtract the original second argument at full width after the
first operation. Twenty-eight Mid refusal tests cover malformed runs,
unsupported block shapes, register classes and operand errors.

## ARM64 immediate selection

Leaves 72 through 127 exercise a local lookup on typed Mid nodes. The
three-bit key records W or X width, add or subtract, and the literal side.
The hit supplies an instruction form. The encoder still checks the actual
literal and the selector resolves the register homes for this operation.
Only addition allows a literal on either side. Expressions with a left
literal and subtraction retain their original operand order via X16.

The 56 cases include zero, 7, 4095, 4096, 4097, the largest shifted field
and the first value beyond it. Thirty cases use a single arithmetic
instruction before RET. The remaining 26 use the register form. The test
checks the immediate encoding or the fallback register fields and reverses
the operands of one subtraction in a disposable object. Both linkers run
the original cases against the baseline and an independent C implementation.

## Constant folding

The selector runs O3's [integer evaluator](../../../compiler/backend/codegen/optimizing/passes/simplify/src/values/eval.rt)
directly on Mid binary operations with two literal operands. It replaces
each with an immediate move before selection. The shared ARM64 encoder materializes
64-bit constants with MOVZ or MOVN and any necessary MOVK instructions.
A single ORR from XZR replaces a longer sequence for encodable masks. For comparison, the same function with folding disabled loads both
literals into X16 and X17 and executes the original operation. The experiment
does no propagation between rows.

The harness checks the following instruction counts including return and
executes both versions against the same references.

| Mid operation | Before | Folded |
| --- | ---: | ---: |
| 64-bit multiply | 6 | 4 |
| Wrapping 32-bit add | 7 | 4 |
| 64-bit left shift by 72 | 6 | 4 |
| Signed 32-bit right shift | 7 | 5 |
| 64-bit XOR with all bits set | 12 | 7 |

This opt-in experiment leaves the compiler unchanged. The normal
[O3 pipeline](../../../compiler/backend/codegen/optimizing/pipeline/src/lib.rt)
runs through x86 selection and allocation. An ARM64 integration needs to
route optimized Mid into selection before that point and establish the
platform ABI for general functions. The experiment bypasses the full
simplification pipeline and directly maps two scalar arguments and one
result onto Darwin registers. It provides no formal proof.

## Integer conversions

Rattle integer `as` requires representability. The initial fixture passed
out-of-range inputs to `as u32`, making its baseline comparison invalid.
The reference now uses explicit truncation for low words and shift counts
and bit-preserving conversions for signed shifts. A minimal check for AND
of the low words of two maximal u64 values should print 4294967295.

    out=$(mktemp -d)
    bash ../../rattle-mac/build.sh repro.crates -o "$out/repro"
    "$out/repro"

## Immediate shifts

Leaves 128–175 exercise LSL, LSR and ASR with literal counts 0, 1, 31,
32, 33, 63, 64 and 65 at both register widths. Mid uses the low five
or six bits of the count. Each body has one bitfield instruction and RET.
The checker verifies both words, then runs the two linked executables
against baseline and the C reference. The [shift proof](../M7-shifts/)
reads the same Mach-O object. This test exercises Mid directly, so it
does not relax source-level preconditions on shift counts.

### Logical masks on either side

Leaves 176–271 cover AND, OR and XOR for both Mid widths and both
literal positions. The selector asks the existing ARM64 bitmask encoder
for a field, then decodes bits 22–10 of the packed AND, ORR or EOR.
It keeps the instruction only if the decoded value equals the original
Mid literal. This check runs during compilation. For W
operations, high bits in the supplied literal conservatively force the
register path. The 48 direct instructions are compared byte for byte
with Apple clang. Another 48 leaves exercise register fallback, including
zero, noncontiguous runs and a mask that fits X but not W. Both linkers
run the same 9,600 new input pairs against baseline and a C reference.

### Register copies in a single return block

A fresh destination of a register move can share the source register.
The selector records the physical register as shared. A later write
through either name discards the trial and reruns the original allocation
from the entry state. Branches and loops keep the original allocator.

The Mid fixture checks that returning an unchanged copy of X0 reduces
three words to RET. Two more cases write through the source or the copy
and require exactly the instruction sequence of the original allocator.
Run `python3 -B check.py` to exercise these before the two linker tests.
