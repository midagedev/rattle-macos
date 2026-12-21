# M7.3 · Internal word arguments crossing the stack boundary

Run `ANTT=/path/to/antt python3 -B check.py`. The general proof is independent
of an object file. It models baseline's internal [slot assignment](../../../compiler/backend/codegen/baseline/src/call/slots.rt)
and [prologue](../../../compiler/backend/codegen/baseline/src/prologue.rt)
for scalar words. This is a Rattle-to-Rattle convention, separate from the
Darwin C ABI.

The first six arguments are already in X0..X5. Given any finite number
of further 64-bit words, `pack` stores the tail in increasing order starting
at the caller's call-site SP. `recover` proves by induction that each
little-endian word survives every later store. `outside` protects every
byte outside this area. After saving FP/LR the callee uses FP+16 as its
stack argument base. `addresses` establishes alignment, equality with the
caller addresses and non-wrapping accesses. `handoff` recovers any argument
by index, allowing arbitrary changes to memory outside the argument area.

The proof assumes fault-free access to sufficient private stack storage,
a 16-byte aligned SP, successful stack guards, correct argument placement
in the first six registers and preservation of the stack argument bytes
before they are consumed. Mixed float and aggregate passing, intervening
calls, traps and general control flow are outside this projection.

The callee reads each argument from the current machine state and writes it
to a distinct local word, descending from FP−24. `spills` inducts over the
number of arguments, proving later local writes preserve both earlier
locals and incoming stack words. `nine` models the actual FP/LR save before
the nine-argument prologue and derives the needed protection from byte
stores. All nine locals, saved FP and saved LR remain readable at the end
of that prologue. The following proofs pick up from that state.

## From baseline code to the projected plan

On Apple Silicon with clang and a trusted Rattle binary, set both `ANTT`
and `RATTLE_BIN` and run `python3 -B check.py`. This builds [app.rt](app.rt)
with baseline and core, links the actual object with the Darwin shims,
checks the exit status 42 and verifies the Mach-O signature. To reuse your
own trusted baseline object, pass it as the sole argument. The checker
links and executes the supplied code. Never pass an untrusted file.

The fixture passes 1 through 8 and 42 to a non-inlined function which
checks the first eight values and returns the ninth. The reader checks the
two prologues, guards and argument instructions and requires agreement
between object and executable, ignoring external overflow branch offsets.
AnTT checks the resolved BL target, frame sizes, caller cleanup, each MOVZ,
the six register moves, three STR/LDR pairs and nine STUR local offsets.
The outgoing stores use SP+0/+8/+16. Callee loads use FP+16/+24/+32.

This checks the extraction against the abstract plan. Python, Mach-O
tooling, primitive instruction effects, control flow through the successful
guards and transfer of input registers remain trusted. The program is
built with --unproved and the native exit status is a regression test.

The combined `linked-handoff` theorem uses the actual MOVZ fields, caller
STR offsets, SUB/ADD immediates and ninth STUR displacement. For arbitrary
initial bytes, an aligned SP with 448 bytes of space and a text base with
representable continuation, it derives the child stack alignment and
outgoing area cleanup equation. It reads 42 from the last local slot, the
caller FP from the saved frame and the BL continuation from the LR slot
after all nine spills. The conclusion is about bytes at prologue exit.
It does not assume a caller may read a released frame.

## Successful comparison path

The extended reader compares the full callee body in the object and linked
program. It guards the CMP/CSET/BFXIL/UBFX idiom and branch shape. For
all eight comparisons, AnTT checks each argument LDUR, literal, temporary
STUR and LDUR, plus the combined conditional and unconditional branch
distance. The projected semantics store a Boolean at FP−104 through FP−160.
`all-taken` reads each tested argument from the current byte image and
proves that the reloaded Boolean is zero. `branch-path` discharges its
premises using the actual literals and the nine-word prologue proof.
The short-circuit failure branches are not required for this input.

## Both returns

The checker now follows the successful path through the two returns.
`return-path` starts from arbitrary memory, aligned SP with 448 bytes
available, a text base, parent FP and return link. It saves the caller
pair before building the outgoing arguments, then composes `branch-path`
with the byte effects of both result spills, frame restores and subsequent
caller transfers. The child reads the ninth value, 42, from FP−88 via
FP−96. It restores the caller's FP and the BL continuation from its slots.
The caller transfers the result via FP−32 and FP−24 and recovers its
own saved FP, link and initial SP. Both LDP increments come from actual
words. The reader pins both RET instructions to X30.

This is a projection of the successful execution. It assumes instruction
fetch and that the checked MOV/LDP/RET sequence has its normal effects.
It does not model asynchronous unwinding, stack-check failures or the
alternate return values for different input tuples.

## Mixed scalar banks

The [mixed lemmas](mixed.antt) treat f64 arguments as 64-bit bit patterns.
After eight leading f64s consume D0 through D7, remaining integer and f64
arguments share the same word stream: X0 through X5 and then stack slots.
`mixed-handoff` derives this projection from the word theorem.
`mixed-locals` permits any finite tail and follows the interleaved reads and
writes into the callee frame. The proof assumes that the first eight vector
and six integer inputs are present, that all arguments are one full word,
and that no conversion changes the bits. It does not address arbitrary
initial interleavings, f32 values, aggregates, or numerical floating point
comparisons.

With both environment variables set, run `python3 -B check.py --mixed`
to build the second fixture, or use `python3 -B check.py --mixed mixed.o`
with a trusted object from [mixed.rt](mixed.rt). This extra build is opt-in.
The BL target selects the direct internal entry rather than the separate
adapter carrying the same symbol name. The object and executable must
agree on the call and prologue. The callee checks fifteen input values and
returns its fifteenth argument, 42.

The checker verifies MOVZ, FMOV, general register moves, stack transfers
and all sixteen local stores. AnTT projects the literal fields into
`decoded-mixed` and recovers four boundary values in byte memory: 8.0 in
D7, 9.0 in X0, 42 at SP and 16.0 at SP+8. Python supplies binary64 constant
encodings. The mixed proof continues from these local slots.

### Comparison flags

`float-predicate` proves the low-byte result of the inequality idiom for
all input words and FCMP equality/unordered flags. AXFLAG combines the two
flags into Z. CSETM and RMIF save and restore unordered in V, so the OR of
the NE and VS results also produces one for unordered comparisons. The
model assumes the stated instruction flag effects. The native probe runs
the actual thirteen words from FMOV through UBFX on 100 ordered pairs,
including quiet NaN, both zeros and both infinities.


### All fifteen conditions

The comparison checker proves each constant equals the input loaded from
its assigned slot. It also proves each floating literal has a positive
normal binary64 encoding. For these finite identical encodings it assumes
FCMP reports ordered equality. The model is not a numeric equality
algorithm for arbitrary encodings such as opposite signed zeros.

The predicate stores start at FP−160. The first thirteen use unscaled
immediate offsets. The last two use MOVN to place −264 and −272 in X17
before register-offset stores and loads. The reader guards the instruction
idioms and AnTT checks the actual offset fields and taken branch distances.
An induction follows the current byte image through all fifteen stores,
proving every reloaded predicate is zero while the argument slots and saved
frame bytes remain unchanged.

### Mixed return

`mixed-return` generalizes over the returned word and all inputs satisfying
the fifteen successful comparison premises. It proves that the selected
word at FP−136 survives the comparisons and passes through FP−152. The
model reads the parent FP and link from the saved pair and preserves every
byte above the two outgoing stack arguments.

For the actual object, `mixed-complete` instantiates those premises and
composes both returns. It uses an arbitrary initial byte image and an
aligned incoming SP with room for 672 bytes (320 caller, 352 child).
The theorem checks the restored caller FP and BL continuation, outgoing
area cleanup, result 42 in the final caller slot and restoration of both
initial frame words and SP. The LDP increments, frame sizes and result
offsets are taken from the machine words. As in the integer case this is
a projection under successful guards, normal instruction effects and
trusted extraction. Alternate error paths and trapping FP modes are
outside the theorem.

## First failing guard

Both native modes also read the three guards and the overflow handler in
the original object and executable. The model checks the signed comparison
when SP candidates and X27 are below 2^63 and the subtractions cannot
wrap. The first failing check depends on available bytes (SP minus X27).

| Check | Nine words | Mixed |
| --- | ---: | ---: |
| Caller frame | 112 | 112 |
| Outgoing area included | 208 | 320 |
| Child frame included | 448 | 672 |

Exactly the stated space passes each check. Every failure skips the
success edge and reaches an unconditional branch whose encoded destination
is the actual _overflow BRK. The reader verifies the CMP operands. AnTT
checks the condition code and branch distances and classifies the first
failure. Native probes execute the actual CMP and B.GE words with X27
one aligned unit below, equal to and above the candidate SP. They return
the decision instead of delivering a trap.

The guards detect insufficient space relative to a soft limit. Each
pre-indexed FP/LR save happens **before** the corresponding guard, so
those bytes must already be accessible. These checks do not prove the
exception delivery, the OS stack mapping or recovery after BRK.

## Short-circuit failures

For each comparison the test changes only the nonzero MOVZ literal of its
input to zero in a disposable object copy. All eight integer and fifteen
mixed variants are linked and run independently. Expected exit codes are
80 for the first comparison group, 81 for the second and 82 for the final
floating comparison. The original object remains unchanged.

AnTT checks the mismatching predicate value, the fallthrough path through
each chain of forward branches, the error literal, the LDP increment and
the RET word. The extractor recognizes the expected CMP, B.EQ, NOP and
MOV/SP/LDP/RET patterns. The error cases exercise finite values, not
floating traps or arbitrary data-dependent branches.

For each first mismatch, `patched-i` checks the original MOVZ value,
the retained opcode and lane, the destination register and the decoded
replacement. `from-caller-i` starts with the logical argument stream
edited at that position. It uses the caller stack packing, entry frame
and register spills to derive the local values required by `early-i`.
The earlier comparisons pass, the failing predicate survives a store and
reload, both saved frame records survive the error path and the caller's
result slot contains the error code.

`changed-slot` works for any logical stream and in-range position.
`replacement-i` allows any 64-bit replacement that produces a mismatch
under the comparison model, with the other fixture arguments unchanged.
Only the zero replacements are exercised natively.

### Physical register transfers

`physical.py` generates straight-line AnTT terms from each baseline
object. The caller writes the MOVZ destination fields, moves the first
eight floating values through X6 into D0–D7 in the mixed call, fills X0–X5
and stores the overflow words. The successful call path updates X30, saves the encoded frame pair and
updates X29 and the guard scratch register. The callee reads the encoded register or
stack source, updates the scratch register and stores each local. The
register files are threaded through every argument transfer, so overwriting
a live argument can change a later read.

`physical-entry` proves equality of the entire resulting byte memory
and the logical entry model for arbitrary initial X and D registers and
arbitrary supplied argument words. `original-entry` instantiates those
words from MOVZ immediates and lanes. Each `from-caller-i` applies the
equality to the edited argument stream. The negative test redirects the
first MOVZ to a different register while leaving the subsequent reads
unchanged.

The proof uses the opcode and frame shapes checked separately for these
two objects. Extraction, instruction semantics, valid stack and code
addresses, and taking the successful guard path remain assumptions. It does not prove a general
allocator, upper SIMD lanes, or IEEE behavior for arbitrary bit patterns.

### Scalar allocation plans

`plan.antt` models the scalar cases of baseline's `Slots::next` and
`next_word` for any finite sequence of word and float arguments. The
number of vector slots already used determines both cursors. The word
cursor equals the prefix length minus the vector count. A float after
the eighth uses a word slot. An integer never takes a vector slot, even
when the word registers are full. Tags 0–7 denote D0–D7, 8–13 denote
X0–X5, and 14 + k denotes the word at call-site SP + 8k.

* `earlier-slot` and `distinct` prove by induction that the next slot
  cannot alias a previously assigned one. `allocated` shows that later
  arguments preserve every earlier value in the plan.
* `planned-fetch` reads the corresponding register or packed stack word.
  `planned-spills` then proves each argument can be read back at
  FP − (24 + 8i), even after all later local stores. It requires alignment,
  adequate room, a non-wrapping outgoing area and unchanged incoming
  stack bytes. A value read back as a word must fit in 64 bits.
* For both objects, `plan-i` checks the computed location against both
  the caller destination and the callee source. `plan-replay` proves
  equality of the entire memory after the physical transfer and the
  plan's byte-level spills, for arbitrary values and initial registers.
  The signatures come from `app.rt` and `mixed.rt` and are specified in
  the test generator.

This covers scalar argument allocation. The plan uses mathematical
counters, so the compiler's offset and size limits still apply to real
calls. The proof does not cover multiword arguments, arbitrary local
layouts, or allocation of temporaries across a function. Agreement with
the compiler is checked on the two emitted sequences. The general proof
is about the modeled rule.

### A two-word argument across X5 and the stack

Run `ANTT=/path/to/antt RATTLE_BIN=/path/to/rattle python3 -B check.py --pair`
or supply `--pair /path/to/pair.o` for an existing trusted baseline build of
`pair.rt`. This mode runs its own mutation set.

The baseline [signature rules](../../../compiler/backend/codegen/baseline/src/signature.rt)
classify fixed 9–16 byte arguments as `TwoWords`. The prologue takes
two successive word slots and writes the second word eight bytes above
the first inside the same local. `two-words` proves consecutive allocation
without consuming a vector slot. `split-slots` proves that exactly five
prior word slots force the X5 / first stack word split. `planned-pair`
allows any prefix and proves that the low-word store leaves the
high-word source intact. The byte model uses complete words. It does
not infer validity of padding in a partially occupied high word.

The fixture passes five u64s, a 16-byte pair of u64s and a final u64.
`split-result` checks both fields and the trailing argument after all
eight words have been spilled. Earlier scalar homes descend, but the
pair fields occupy increasing addresses within a single home.

`pair.py` matches the caller and prologue projection in the object and
signed executable. `source-to-local` starts with decoded MOVZ constants,
spills and reloads the pair in the caller, and applies `pair-locals`
to the encoded register and stack transfers. It yields 6 at FP−72, 7
at FP−64 and 42 at FP−80. The emitter uses FP−64 for the second field.
`high-field` checks its normalization to FP−72 + 8 given sufficient
frame space. Changing the low or high literal in separate temporary
objects must produce exit codes 81 and 82 respectively, while the
original returns 42.

The extractor checks instruction forms and selects the successful
guard path. The proof assumes the frame setup, register preservation
by guards, valid addresses, modeled instruction effects and a valid
layout for the two u64 fields. Execution after the incoming stores
is tested natively. Larger fixed arguments passed by address and
multiword return values are outside this test.

### Indirect arguments and aggregate results

Use `ANTT=/path/to/antt RATTLE_BIN=/path/to/rattle python3 -B check.py --address`
or supply `--address /path/to/address.o` for a trusted baseline build of
`address.rt`. This mode checks the argument and result of one call
together. The argument is a 24-byte triple. The result is a 16-byte pair
with the last and first fields in that order.

The generic result model follows
[`result_register`](../../../compiler/backend/codegen/baseline/src/call/slots.rt),
[ARM64 register numbering](../../../compiler/backend/arm64/assembler/src/encode.rt)
and [result transfers](../../../compiler/backend/codegen/baseline/src/call/results.rt).
It uses X6, X2, X3, X1, X0, X4, X5 in that order. `many-results` proves
that any of up to seven full words survives all later register updates
and destination stores. `take-two-result` covers the special two-word
case where the caller reuses X6 to store the second word from X2.
The physical test covers two words. The larger result counts are checked
at the model level.

`address-word` covers a forward copy from a higher caller area into a
lower local. The destination temporarily stores the source pointer, then
the first data word overwrites it. The model requires a representable
pointer and disjoint areas. `copy-above` and `copied-word` prove source
preservation and value transfer for any number of complete words. This
is a model for such copies, not a claim that all argument types require
a particular copy sequence.

The object test checks the frame and operand shapes before and after
linking. `indirect-values` constructs the triple from MOVZ literals,
saves the frame record, follows X0 through the pointer spill and X1
reload, and applies the three-word copy. `rearranged` follows both
temporaries through the callee's result home. The register transfers
then put 42 and 6 in the caller's result slots. Mutated objects changing
the first or last input must return 81 or 82 instead of 42.

Instruction classification and mapping to the modeled operations
remain trusted. Separate offset checks justify normalization to the
caller and callee bases. The proof assumes successful guards, valid
storage and little-endian memory. The execution after result reception is tested
natively. The test does not prove an arbitrary address lifetime or
cover returns larger than seven words.

`select-epilogue` checks the exact ADD SP, LDP and RET words extracted
from the callee. `preserve-results` proves the modeled writes leave
X0–X28 untouched. The value-transfer proof threads the registers through
these writes before the caller consumes X6 and X2. `select-record`
proves that copying the indirect argument and assembling the return
value do not modify either saved frame word. `select-resumes` checks
that SP and FP are restored and the decoded RET register contains the
address immediately after the caller's BL for an arbitrary in-range
text base. The four epilogue mutations redirect the LDP outputs to
X6 or X2, change the increment or select the wrong RET register.
Instruction effects and fault-free execution remain modeled assumptions.

### Several two-word arguments among scalars

The `--pair` mode also checks [homes.antt](homes.antt). The general
theorem takes a flattened word and floating-point argument stream.
`WellPaired` marks the first word of each two-word value, requiring a
second word in range, no overlapping starts and no floating slot for
either field. For a dense layout with eight-byte homes, reversing the
two adjacent home indices makes the fields ascend in memory while
successive locals descend. `order-twice` proves that applying this
permutation twice restores the original index. `homes-apart` establishes
byte disjointness even when the next store is at a higher address.

`placed` proves by induction that each argument word survives all later
spills, including any number of non-overlapping pairs. `place-above`
preserves the frame record and incoming stack arguments. The generated
`replay-homes` identifies the planned memory with the physical replay of
`pair.o`. `all-pair-locals` reads back every one of its eight words.
Negative tests include overlapping starts, a missing final word,
moving the pair to the wrong index, incorrect field spacing and reuse
of the first input slot.

The proof assumes the flattened signature, sufficient aligned storage,
and the dense local layout. It covers neither arbitrary padding and
alignment choices nor the lifetime of compiler temporaries. Only the
single-pair fixture is tied to an emitted object.

## Mid integer argument registers

Run `ANTT=/path/to/antt python3 -B mid.py`. This separate check needs
the source checkout and AnTT. It reads the baseline `WORD_REGISTERS`
order, checks it against `word_register` and projects each name through
the ARM64 assembler's [number](../../../compiler/backend/arm64/assembler/src/encode.rt)
function. It also checks the arity gates, the Mid home assignment loop
in [select.rt](../M6-o3/select.rt) and the preserved seven-word frame
prefix checks in [adapter.rt](../M6-abi/adapter.rt).

[The proof](mid.antt) covers one through six scalar integer arguments.
For arbitrary distinct Mid register IDs below 64, `accepts` establishes
the sentinel checks. Conversely, `lookup` and `separate` prove that every
accepted list has distinct IDs and homes in parameter order.
`mid-input` follows each value from the logical argument bank through
the physical map and the successful guard to the register selected by
its Mid ID. The guard writes X29 and X6. The proof decodes the SUB fields
for every 12-bit immediate, including the aligned subset the adapter
accepts. `clobber` exhibits the new X6 value for a non-wrapping frame.
The seventh argument in the baseline convention lives on the stack.

Source extraction and the correspondence between the checked fragments
and their operational meaning remain trusted. The model assumes lowering
keeps the scalar parameters in order, valid register IDs and slices,
a successful guard with valid frame storage and no underflow. It tracks
integer register values up to Mid body entry. Subsequent register reuse,
control flow, stack parameters, wrapper paths and foreign calls are
outside this proof. Negative checks change the source fragments and the
formal model independently.
