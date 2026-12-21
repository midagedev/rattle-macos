# M7.7 — ARM64 boolean result selection

Run `ANTT=/absolute/path/to/antt python3 -B check.py` for the Apple
assembler, native checks, source mapping and proof mutations. For the
proof alone run `"$ANTT" check --no-cache -j 1 --no-advice src/Lib.antt` from this
directory with the existing assembler proof mounts available.

For EQ, NE, HS, LO, VS, VC, HI, LS, GE, LT, GT and LE, the declarations
`cc-0` through `cc-3` and `cc-6` through `cc-13` certify the four
instruction words involved in this substitution.

| Original | Replacement |
| --- | --- |
| CSET W17, cc | CSET W6, cc |
| BFXIL X6, X17, #0, #8 | |
| UBFX X6, X6, #0, #8 | |

The condition field of CSINC uses the inverted condition. The proof
decodes this field and invokes `A64Branches.opposite` with all four NZCV
inputs. The exact BFXIL word preserves the incoming high bytes of X6,
then UBFX discards them. Both sequences return the same zero or one in
X6 for every incoming register map. They preserve NZCV, agree on every
register except X17 and advance the PC by 12 and 4 bytes respectively.

The semantics specialize CSINC to two zero sources and the bitfield
operations to the certified low-byte forms. The observations cover
general registers, flags and a linear PC in a non-wrapping code span.
Applying the rewrite requires X17 to be dead at the exit, no incoming
control transfer to an interior instruction, and relocation of subsequent
code and references. This local theorem does not establish those
conditions, the emitter's choice of words or actual hardware behavior.

## Source-level boundary

The [M6-bool patch](../M6-bool/enable.py) targets the paired emissions
in [Codegen::set](../../../compiler/backend/codegen/baseline/src/number/scalar.rt).
A standalone Set preserves the other bytes of the destination, so that
case must keep the old implementation. Here the instructions are adjacent,
with no label or symbol reference between them. The choice is made
before layout. Both paths call the same Flags.condition helper first.

* `scratch` exhausts the upstream Register constructors. `visible`
  establishes agreement on all 16 mapped registers, including Rax at X6.
  X17 is outside this mapping. Assembly-specific uses of X17 across the
  boundary still require a separate liveness check.
* `cmp-execute` uses M7-flags to identify NZCV after a 64-bit subtraction
  and proves the X6 result against upstream Machine.execute for Set and
  ZeroExtend on Rax, for all ten integer predicates and all operand bits.
* `carry-source` covers Below and AboveOrEqual when C is the carry flag.
  `combined` models the effect of the shared CFINV prefix for Above and
  BelowOrEqual in this mode. The NZCV preservation claim begins after
  this prefix. `unordered` connects VS and VC to Machine.test on floats
  assuming that V already records an unordered comparison.

The fold requires valid incoming flags. The assembler rejects Unknown
flags and parity after integer operations. The proof does not validate
the floating-point flag producer, CFINV encoding, control-flow layout,
or compilation of the staged source patch.

## Scratch liveness on an emitted object

Run `python3 -B scratch.py path/to/native.o --mutations` on a thin arm64
Mach-O object with zero-based __text and Xcode's LLVM tools. Supply both
control and optimized objects in separate invocations when available.

The source audit found the following boundaries in the ARM64 assembler.

* `encode.rt` uses OPERAND for X17. Register operands come from the
  checked map or a fresh copy of SP. Immediate and memory operands write
  the temporary before returning it. Set writes W17 before BFXIL and
  trailing-zero count puts RBIT before CLZ.
* `machine.rt` uses SCRATCH2 for X17. The conversion, address, CAS and
  wide-sign sequences initialize it locally. The floating-point parity
  sequence instead uses SCRATCH (X16) for CSETM and RMIF.
* `flags.rt` uses CFINV for carry normalization and selects VS or VC for
  floating-point parity. Neither path reads an old X17 value.

The object check decodes every candidate and walks its successors until
a full overwrite, return or trap. It follows both B.cond edges, treats
subsequent substitutions as transparent to X17 and explores fallthrough
after direct calls even if X17 could survive the call. A visited-PC set
handles joins and cycles. Only listed instructions without implicit
X17 inputs are accepted. Explicit uses require a raw opcode proving a
full overwrite from independent inputs. Unknown instructions fail.
Direct branches into an old triple's interior also fail.

The mutation pass checks a same-size substitution with NOP padding on
old objects. It rejects an X17 read, MOVK partial write, load through X17
and a read on only the taken branch. This is object-specific evidence.
It trusts LLVM disassembly for explicit operand identification, the
Darwin ABI's exclusion of IP1 from arguments and results, normal trap
termination, and the absence of indirect or relocated interior entries.
It does not audit arbitrary inline assembly or prove the linker.
