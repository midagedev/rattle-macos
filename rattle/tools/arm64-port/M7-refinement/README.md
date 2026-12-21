# ARM64 register operations and the upstream abstract machine

Run `ANTT=/absolute/path/to/antt python3 -B check.py` here with Python 3.10+,
rustc (tested with 1.97.1) and the [bootstrap mounts](../M7-branches/README.md). The script
generates the concrete theorems in a temporary directory. Checking just
`src` omits the concrete emitter checks.

The reference is `execute` for Mov, MovAbs, ZeroExtend and SignExtend from the original
[Machine.antt](../../../compiler/backend/x86/assembler/specs/Machine.antt).
These instructions ignore the two extra arguments, both set to zero. The
script checks that the mounted Machine, Loaded, Instructions and Encoding
modules match the checkout and imports the upstream model directly.

## Register moves

The harness extracts the register arm of `mov` with the Source enumeration
restricted to Reg and Imm. It requires exactly one emitted word for each of the
256 ordered pairs. All 16 self-copies are included. The 225 pairs without
SP must encode ORR with XZR, no shift and the source in Rm. The other
31 pairs must encode ADD immediate with zero offset. In that form field
31 denotes SP. The proof checks the fixed bits and both operands, then
uses a shared theorem for register correspondence after copying. The
copy operation models the architectural effect of these two forms.
Memory operands are outside this check.

## Signed 32-bit immediates

The symbolic pair theorems cover every signed 32-bit value for destinations
other than SP **when expressed in the specified two-word form**. A
nonnegative value n starts with MOVZ of its low halfword. A negative value
−1−n starts with MOVN of the low halfword of n. MOVK replaces bits 16–31
with the high halfword of the signed value. Four more theorems cover
single MOVZ or MOVN instructions at shifts 0 and 16. The model reads the
initial instruction's inversion, shift, value and destination fields and
assumes the second instruction is MOVK at shift 16. Separate word equalities
check that shape against the actual bytes.

The Rust harness runs the extracted Imm arm, including the original
`imm::materialize`, for 14 constants at every destination. AnTT checks
224 sequences, including the X16-to-SP copies. These finite checks connect
the symbolic forms to compiler output for the selected inputs. They do
not prove the general selection algorithm. The MovAbs check below exercises
the same constant emitter with the logical-immediate shortcut.

## Arbitrary 64-bit constants

The `movabs-overlay` theorem proves that writing the four halfwords in
ascending order to any initial 64-bit value implements MovAbs for every
64-bit constant. The `seed-z` and `seed-n` lemmas identify the first
replacement in an all-zero or all-one word with MOVZ or MOVN. The
`skip-same` lemma permits omission of a write when the lane already
matches. This covers the arithmetic used for sparse and dense constants.

For ORR from XZR, six symbolic theorems cover element sizes 2 through
64, all valid counts and canonical rotations. They check field decoding
against a mask specification that rotates a run of low ones and repeats
the element by multiplication. The small-size statements are generated
from the 64-bit theorem. Each proves register correspondence to MovAbs
for ordinary destinations. The architectural meaning of the mask and
wide-immediate operations is assumed.

The test independently constructs all 5,334 distinct logical immediates
by placing individual bits. It also tests every four-lane combination of
0, 65535, 0x1234 and 0x89AB. After deduplication this gives 5,576 inputs
to the extracted `set_constant` path for Rdi (X0). The checker requires
the exact ORR word or independently decodes a MOVZ/MOVN and up to three
MOVKs. It generates additional AnTT claims for one representative per
observed instruction shape and length. On arm64 macOS, Apple clang builds
a temporary library from the validated instructions and each result is
checked on the CPU. Other hosts explicitly skip native execution.

This checks the emitted choices on finite inputs. It does not prove
that the compiler always chooses an applicable shape, that ORR is always
preferred over multiple moves, or that scratch-register handling works
for every possible 64-bit SP assignment.

## Extensions

The harness checks all 128 combinations of signedness, register and width.
For each 8-, 16- or 32-bit extension it proves that the emitted bitfield
word matches the expected encoding and the decoded
[register step](../M7-bitfield/src/Lib.antt) preserves `Matches`. All 16
abstract general registers still agree after execution from any initially
corresponding states. Each signed case uses the general `signed-step`
theorem to establish the 64-bit result bound. For Bits64 the script checks
that no bytes were emitted and a shared identity theorem requires the
original destination to fit in 64 bits.

The upstream `InRange` and `CanExecute` predicates impose no additional
restriction on Rsp for these operations. For narrower extensions, the
emitter copies SP into X16, extends there and copies back. The proof checks
both ADD-immediate prefixes including the zero immediate and decodes the
register operands. Slot 31 denotes SP for these copies. X16 is scratch
and outside the correspondence. This does not establish alignment, stack
validity, or that a particular program may safely change SP.

Sixteen negative claims run together in a second uncached check. Each must
fail in the expected declaration. They change the destination, width,
encoding, signedness, identity bound and source of the final SP copy.
Three MovAbs mutations change rotation, MOVN inversion and the high lane.
Three immediate mutations change a MOVK payload, inversion bit and halfword.
The four register move mutations change the ORR zero operand, ORR source, ADD
immediate and SP self-copy destination in the actual word under test.

## Limits

* The harness compiles the relevant unchanged functions extracted from
  [encode.rt](../../../compiler/backend/arm64/assembler/src/encode.rt)
  and the data encoder with rustc. It checks the dispatch text and calls
  the helper directly. Extraction, generated types, Rust execution and
  equivalence to the Rattle build remain assumptions.
* The ARM64 side uses a mathematical model of the decoded instruction.
  There is no proof here of processor execution, flags, memory, PC, code
  loading or control flow. The upstream abstract machine is a reference
  for the register result. Its x86 processor proof does not transfer.
