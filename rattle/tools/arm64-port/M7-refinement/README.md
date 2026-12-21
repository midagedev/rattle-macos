# ARM64 register operations and the upstream abstract machine

Run `ANTT=/absolute/path/to/antt python3 -B check.py` here with Python 3.10+,
rustc (tested with 1.97.1) and the [bootstrap mounts](../M7-branches/README.md). The script
generates the concrete theorems in a temporary directory. Checking just
`src` omits the concrete emitter checks.

The reference is `execute` for Mov, MovAbs, Set, Cmov, logical and arithmetic Alu operations, ZeroExtend and SignExtend from the original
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

The selection model follows the four iterations of `wide_moves`.
`advance-ok` proves that skipping a halfword, starting with MOVZ or MOVN,
or continuing with MOVK has the same value effect as an unconditional
replacement. The invariant tracks both the initial empty plan and the
untouched high lanes. The all-skipped case represents MOVZ or MOVN with
immediate zero and costs one instruction. `planned` proves the final value
for either initial fill. `size-choice` proves that comparing the counts
of zero and all-one lanes chooses the shorter wide plan, allowing ties,
with length one through four. This compares just the two wide plans.

`selection` uses ORR only for a plan longer than one word and an available
mask. Its register result agrees with MovAbs provided a successful
recognizer returns a mask decoding to the requested value. It does not
require a successful match whenever one is possible.

### ORR recognition and encoding

For all six element sizes the `sound-*` theorems discharge that mask
premise from the following facts about a successful recognition.

* `Period` records the successful rotate-right test at the final period.
  At size 64 it follows from the 64-bit input bound.
* `Accepted` records the bounds on count and trailing bits, the zero
  remainder from the trailing bits, and the comparison after shifting.
  The run is either in the low element or its width-limited complement.

`run-sound` proves both branches yield the original element after rotating
the encoded run. The original word follows from periodicity. `physical-sum`
checks that ORing the instruction prefix, 13-bit field, XZR source and
destination bits equals the arithmetic encoding. The composed theorem
uses the decoded destination and mask to refine MovAbs for every ordinary
destination.

The `host-*` theorems discharge those period and run facts. They model
the halving loop with its early exits at sizes 64 down to 2. For a
nonzero input below all ones, `found-period` and `nontrivial` prove
that the computed period repeats a nonempty, nonfull element. Induction
over the element width proves population and trailing-zero bounds and
exact divisibility by the corresponding power of two. Two further
inductions show that counting in a 64-bit register agrees with the
element-width computation. This includes the complemented 64-bit value
used to count trailing ones.

For each possible loop exit, only the input and register bounds, the
computed exit and the successful shifted-run equality are required.
The model uses upstream AnTT bit counts and arithmetic rotation. Agreement
of these operations with Rust intrinsics and of the modeled control flow
with the compiler implementation remains a trust boundary. Completeness
of recognition is tested on the finite mask set.

The test independently constructs all 5,334 distinct logical immediates
by placing individual bits. For each mask it checks the recognizer premises,
the actual inverse decoder and all 31 ordinary destination encodings,
giving 165,354 comparisons with `logic_imm`. Twelve concrete claims
instantiate both recognition branches at each element size in AnTT.
The checker also tests every four-lane combination of
0, 65535, 0x1234 and 0x89AB. After deduplication this gives 5,576 inputs
to the extracted `set_constant` path for Rdi (X0). The checker requires
exact agreement for the raw wide plan, logical-immediate recognizer
and selected words, including tie breaking. It also decodes MOVZ/MOVN
and up to three MOVKs independently. One concrete representative for each
of the 81 four-lane combinations (zero, all ones, other) checks the
symbolic model against the emitted choice, length and result in AnTT.
It generates additional AnTT claims for one representative per
observed instruction shape and length. On arm64 macOS, Apple clang builds
a temporary library from the validated instructions and each result is
checked on the CPU. Other hosts explicitly skip native execution.

This checks the emitted choices on finite inputs. It does not prove
that the compiler always chooses an applicable shape, that ORR is always
preferred over multiple moves, or that scratch-register handling works
for every possible 64-bit SP assignment.

## AND, OR and XOR immediates

`transfer-mask` transports the decoded mask from ORR with XZR to an
in-place logical instruction by changing the prefix and source register.
For ordinary destinations the register proofs cover ANDS, ORR and EOR
with a mask representing the upstream integer operand. AND and OR also
preserve the upstream zero-result observation. XOR has unknown flags in
the reference. The `test-result` theorem verifies that the TST after ORR
and EOR reads the updated destination twice, uses no shift, writes to
the zero register and tests the result itself.

The extracted logic helper must use its immediate arm. The harness
deliberately fails if a representable mask triggers register fallback.
It compares 992 masks representable as sign-extended i32 values for
three operations and 15 ordinary destinations, including the extra TST
where required. Eighteen concrete words instantiate the AnTT transfer
and register proofs. On Apple Silicon each X0 sequence runs twice per
input, once returning X0 and once returning the zero condition via CSET.
Six inputs per sequence yield 17,856 result and Z checks, including XOR.
The suite omits SP, memory sources, unrepresentable immediates and
observable flags other than Z for these operations.

## AND, OR and XOR register operands

Each of the 768 combinations of operation and ordered register pair has
an emitted-word comparison and a register correspondence proof. Ordinary
pairs instantiate the general decoded instruction lemmas. The general AND
and OR results include the abstract zero observation. The harness checks
the TST bytes separately where required.

For SP as destination or source the model composes scratch copies via
X16 or X17, respectively. All SP claims concern only mapped register
values. Scratch liveness and the validity of the resulting stack remain
assumptions. The extractor keeps the register arm of `operand` and checks
the mode of the returned flags. It omits memory operands and constants
that require materialization as an extra register.

On Apple Silicon, the X0/X0 and X0/X1 variants execute with six values
for each input, for 216 result and zero-condition checks. The native
tests never overwrite SP.

## ADD, SUB and CMP with register operands

For ordinary registers, the AnTT model checks the unshifted X instruction
fields and proves register correspondence for each of the 675 words.
The two inputs must be 64-bit values. ADD exposes the arithmetic carry,
SUB exposes its inverse as borrow, and CMP uses XZR and leaves the
registers unchanged. For CMP, the reference comparison agrees with Z,
not-C and N xor V for equality, unsigned below and signed less respectively.
Only the flags exposed by the reference are required of ADD and SUB.

The harness tests the exact `arith` helper and compares 768 emitted
sequences and assembler flag modes including SP. When SP is the source
a copy via X17 is required. When SP is the left operand the helper uses
the extended-register form. ADD and SUB writing SP set the tracked flags
to Unknown. These SP cases are byte and metadata comparisons only and
callers must not depend on preserved arithmetic flags there.

On Apple Silicon the X0/X1 and X0/X0 cases each run for 81 input
combinations, including wrapping and signed extrema. The harness reads
NZCV using MRS and compares all four flags with integer arithmetic,
as well as checking X0, for 486 cases.

## ADC and SBB with register operands

AnTT proves register correspondence for the 450 ordinary pairs and both
initial carry polarities. The incoming C bit must represent the reference
Below condition either directly or inverted, as specified by the current
assembler mode. The proof models CFINV as inversion of C and normalizes
the input for ADCS or SBCS. ADC produces the reference carry. SBB produces
both the reference borrow and signed-less observations, including the
case where the right operand plus borrow reaches 2^64. The proof assumes
that the input flags are available. It does not establish that a caller
supplies a meaningful Below condition.

The harness extracts `with_carry` and the original carry methods from
`flags.rt`. It checks 2,048 sequences including SP, all four defined
input flag modes, any scratch moves, the exact CFINV decision and output
mode. SP sequences are checked at byte level. X0/X1 and X0/X0 execute on
Apple Silicon with both incoming flag polarities produced by actual CMN
or CMP instructions. For 1,296 cases the returned value and all NZCV
bits must agree with a signed and unsigned Python calculation. The CPU
must support CFINV for these tests.

### Establishing the first carry

The `Starts` proofs for all 675 ordinary ADD/SUB/CMP words take arbitrary
initial flags. They establish `Live`, which combines register agreement,
64-bit bounds, permission to read Below, and the correct polarity of C.
Each of the 450 ordinary ADC/SBB words satisfies `Continues`, consuming
and re-establishing this invariant. The `append` lemma therefore extends
a proved path by one more operation without a fresh carry assumption.
This rule applies to straight-line chains with no intervening flag writes
or control transfers. It models normalization as conditional inversion
and tests the assembler's decision to emit CFINV separately.

The harness concatenates actual producer and consumer sequences for all
12 combinations of ADD/SUB/CMP followed by two operations chosen from
ADC/SBB. The first consumer reads the producer's destination and the last
reads its own destination twice. The 972 Apple Silicon cases verify the
final register and all NZCV bits without a synthetic initial carry.

## SET and CMOV after integer CMP

The 10 non-parity conditions use the same subtraction flags as CMP.
AnTT compares each predicate and the inverted predicate needed for CSET
to the upstream `test` on `compared` flags for arbitrary 64-bit operands.
`choose-ok` checks X-form CSEL selecting source or old destination.
`set-ok` checks the W-form CSINC alias CSET into X17 followed by BFI of
eight low bits. Both prove register correspondence and preservation of
the abstract comparison. The caller supplies the result of CMP. Other
flag modes, including floating comparisons, are outside these claims.

The extracted helpers and original condition selector emit 2,720 checked
sequences across all register combinations and all 10 conditions. AnTT
instantiates 30 examples for X0 with an X0 or X1 source, or SET of X0.
On Apple Silicon these sequences run immediately after CMP X0,X1 on
81 pairs of inputs each, for 2,430 results. SP variants are byte checks
only.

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

Thirty-eight negative claims run together in a second uncached check. Each must
fail in the expected declaration. They change the destination, width,
encoding, signedness, identity bound and source of the final SP copy.
Three change a CSEL source, a CSET condition and its scratch register.
Two reverse the carry polarity of a producer or consumer.
Three change carry inversion, the ADC opcode and an SBB source.
Three change ADD flag generation, CMP destination and borrow polarity.
Two change the register source for an alias and an SP operation.
Three change the TST destination, ORR opcode and EOR register.
Two change the period search and the population bound.
Two change the ORR field stride and a concrete rotation.
Two mutations change the seed selection and a concrete plan claim.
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

### Register multiplication

The product harness compares all 272 register sequences and the transition
to unknown flags with separately constructed encodings. For all 15 ordinary
sources AnTT checks the actual UMULH, MUL, MOV sequence against Machine.Mul,
including RAX/RDX aliases. X16 is outside the abstract register map. The
instruction classes are checked by Python before AnTT evaluates their operand
fields. Imul has a general low-product theorem for ordinary registers and
two concrete emitted witnesses. The SP paths are byte checks only.

On Apple Silicon the harness observes the low and high halves in separate
calls, including squaring and multiplication by the old RDX. These tests
assume hardware multiplication semantics and the host ABI. The model uses
natural products of 64-bit input words and projects register results only.

### Register division

The byte comparison covers 32 signed and unsigned sequences, including SP
and RDX. For unsigned Div, AnTT checks the UDIV, MSUB and MOV fields of
all 14 ordinary, non-RDX sequences against the upstream register projection.
RDX must start at zero and the divisor must be positive. Thus RDX itself
cannot serve as a valid unsigned divisor. The natural-number MSUB model is
justified by the proof that the product of quotient and divisor does not
exceed the dividend. Inputs represent 64-bit words.

Native probes check both quotient and remainder against integer truncation
toward zero. They exclude zero divisors and signed MIN / -1 as required by
the assembler contract. Caller preconditions remain obligations outside this check.

For signed Idiv the Sdiv module proves that the modular MSUB following
truncating SDIV reconstructs the signed remainder, even for negative
dividends and divisors. The proof moves signs across modular products
and uses quotient/remainder decomposition on magnitudes. SDIV itself
uses the signed quotient specification from Machine. The check assumes
the processor implements that operation. The theorem checks the actual
operand fields for all 15 ordinary divisor registers, including X6 and X2.
Python guards the opcode classes. The register projection of Machine.Idiv
ignores the old high dividend half except when it is the divisor. The
x86-compatible caller must still provide sign extension and rule out
signed overflow. No trapping behavior is established.

The CQO check extracts the dispatch expression and validates the emitted
ASR X2,X6,#63 against the signed bitfield model. AnTT proves agreement
with Machine.Cqo on all mapped registers for any word in RAX and composes
this step with Idiv Rsi. Native signed division probes now use this emitted
word to initialize X2. These tests do not assert that every caller emits
CQO before division.
