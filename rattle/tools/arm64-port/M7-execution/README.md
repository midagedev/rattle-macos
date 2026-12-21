# Following a native call one instruction at a time

Run the [native path check](../M7-path/) or, with its artifact directory
still available, run `ANTT=/path/to/antt python3 -B check.py DIRECTORY`.

The bridge uses the [MIR item matcher](../M7-mir-step/) and copies three
spans of the signed executable into the AnTT project as byte lists.
The [Mach-O parser](../M7-layout/macho_facts.py) separately locates the
file bytes for 33 instruction words using the load commands. It generates
a sparse file image, segment and section bounds, and an AnTT fetch proof
for each word. The physical PC in `run-at` reads that image through the
segment mapping. Only the length of the fuel list controls the step count.

For slides divisible by four, [Fetch.antt](Fetch.antt) checks instruction
alignment, file-backed segment bounds and read/execute permissions at every
fetch. The [layout proof](../M7-layout/) supplies the raw words and the
permission checks for all 33 possible PCs. The checked reader takes each
word from the mapped text after all 382 rebases. The proof uses
`text-intact` for each of its four bytes. The `rx-linked-load` theorem
uses only the checked reader. An absent word maps to the unsupported opcode
in the model. The older arithmetic result for unaligned slides still uses
the raw mapping and makes no claim about hardware execution.

At each step `checked-trace` needs two facts. The current PC must match
the claimed address plus the slide, and the corresponding mapped word
must match the bytes used by [Run.antt](Run.antt). This joins the file
mapping and execution proofs, including the branch to the trap handler.
Tests substitute an adjacent fetch proof at both entry and the guard.

## From the verdict to the call

The first window contains 1,024 bytes of the verdict. [Wire.antt](Wire.antt)
finds the end of the eighth unit in AnTT. It uses Rattle's
[reference decoder](../../../compiler/encoding/specs/Format.antt) and
[byte-oriented primitives](../../../compiler/encoding/specs/Primitives.antt)
to read the header, canonical list counts, names and packed byte strings.
An independent walk must agree on every ID, name and payload, the
function and declaration lists and the exact unread suffix. The same
decoder must accept just the consumed bytes and reject both a missing
final byte and a long encoding of the short count 15.

[Envelope.antt](Envelope.antt) evaluates the caller and callee bodies
from the reference decoder's result. It checks the four-byte limits
field against the fixture value 128 and
requires eight distinct IDs, including the two intervening declarations.
It checks that the entry ID names `app::main` and that the call operand
names the ID of `mylib::next`. Both extracted bodies must equal those
matched against the compiler replay. The `verdict-to-return` theorem
connects evaluation of these bytes to X6 after 30 mapped instructions.

[Companions.antt](Companions.antt) checks the other four functions and
two declarations in the prefix, using upstream `Sound.accepts` and exact
payload consumption. The ninth unit is empty. Python proposes a second
window after unit 10. The full-image check below verifies its location. AnTT decodes units 11–13 there as an empty unit,
the type declaration `global::Lease` and another empty unit. It checks
the declaration shape, its name and ID, disjointness from the prefix
and exact consumption of the window.

The verdict predicate requires the companion checks for both the actual
and symbolic caller. AnTT reconstructs all nine named records of the
`app`, `mylib` and `global` replay files, accounting for the different
order of the allocator functions. It checks the empty foreign-name
lists and the exact position of the trailing checksum in each file.
It checks a shared 16-digit hexadecimal compiler version across the three
MIR files and their object headers, file kinds, empty versions section
and limits. It recomputes all nine IDs using
[Rattle's ItemId specification](../../../compiler/base/specs/Item.antt).
A negative test changes the entry ID consistently in all three locations.
The replay records still agree, but the path-derived ID rejects the change.

This recognizer is specific to the fixture's unit ordering, short names
and zero- or one-item units in these two slices.
[wire.py](wire.py) stages the upstream
format and primitive modules with the target-independent UTF-8 recognizer
from [core](../../../library/core/specs/Text/Str.antt). The decoder checks
each name as UTF-8. Tests reject stray continuation bytes, overlong
sequences, surrogates, out-of-range code points and split characters.

### Packed MIR functions

[Packed.antt](Packed.antt) uses the upstream
[Sound.accepts](../../../compiler/mir/specs/Internal/Sound.antt) predicate
and [function shape](../../../compiler/mir/specs/Internal/Shapes.antt)
for both functions, including the packed statements. It also requires
exact consumption of the function and its statement stream. It uses
[Rattle's parser combinators](../../../compiler/mir/specs/Internal/Parser.antt)
to read the direct call, constant argument, strict u8 addition and returned
locals. The call target must match the eighth unit. The resulting argument
and increment feed the language evaluator in the return theorem. The
previous exact-layout decoder independently checks the same result.

The four upstream MIR modules are staged in a temporary directory with
module paths redirected to that project. The general typed
[Grammar](../../../compiler/mir/specs/Internal/Grammar.antt) needs generated
MIR types outside this bootstrap setup. The two concrete projections
therefore spell out its variant tags and field order. This checks the
observed programs and does not establish agreement for other MIR forms.
Negative tests change tags, byte lengths, a call target, the operator,
overflow mode, input local and return locals.

### Checking the entire verdict

[Coverage.antt](Coverage.antt) checks the other 331 records in the
reference build. [coverage_pages.py](coverage_pages.py) splits the
original file into 1,024-byte pages independently of record boundaries.
It separately proposes starts and lengths in groups of up to eight
items. Each item can span two pages. AnTT reads each proposed range
from those pages, requires the wire decoder to exhaust it and checks
the payload with the same upstream acceptance and consumption tests
as the prefix. The six lists cover 253 functions and 32 declarations
in unit 10, five of each in unit 14 and 26 and ten in unit 15.

The `audit` predicate requires contiguous ranges and exact list counts.
It joins the independently decoded prefix to unit 9, the two streams
of unit 10, the full lease window and both streams of units 14 and 15.
It requires the expected empty optimizer hints and exactly eight
checksum bytes at EOF. `covered` identifies the two execution windows
with those ranges and the decoded prefix length with the start of unit
9. Both the ordinary verdict and the symbolic literal theorem require
this check. The symbolic theorem varies only the caller byte in the
prefix and the matching replay record. It keeps the checked tail fixed.

The tests move group boundaries, change two adjacent sizes while
preserving their sum, damage each of the six streams and alter counts,
UTF-8, hints and file length. No compiler rebuild is needed.

### Global IDs and replay equality

[Replay.antt](Replay.antt) uses the same checked ranges to read all
331 remaining IDs and full named records. It compares those bytes
directly with six streams projected from the compiler replay. Each
stream has to agree in order, number and contents, including every
ID, UTF-8 name, length and packed payload. Function streams and
declaration streams are separate. Byte equality transfers the verdict
shape checks without running the same parser again on the replay.

The `inventory` list in [Envelope.antt](Envelope.antt) combines the
first eight decoded IDs, the lease declaration ID and the other 331
IDs. The `covered` proof requires exactly 340 distinct IDs and complete
replay agreement for the checked execution. The tests inject duplicate
IDs within and across streams without changing the total count. They
also alter IDs, names and payloads independently for each of the six
streams, and omit, duplicate, reorder or misclassify replay records.

Python supplies the file bytes, object header lines and executable image.
[replay_records.py](replay_records.py) selects the 331 raw records from
`heap.mir`, `os.mir` and `core.mir` by verdict ID, preserving crate
order. AnTT trusts that extraction for the replay files. The full
verdict side is checked directly against its pages. Python still checks
the checksum values, the other crate headers and uniqueness across all
28,616 replay records, including those omitted from the verdict.
The proof covers framing, shape and replay equality for the selected
340 records. It does not establish execution semantics of every item.
It assumes that the inputs belong to the same build and the verifier
accepted the verdict.

## The linked function in isolation

[Leaf.antt](Leaf.antt) starts at the mapped entry of `mylib::next` with
arbitrary X0, return address, frame pointer, accumulator and word map.
For an entry SP from 112 through 2⁶³−1 and a stack limit at most SP,
the two paths are as follows.

- With 112 or more bytes available, `leaf-return` follows all 16 instructions
  through RET, restores SP, FP and LR, and describes the final word map.
  For any low byte from 0 to 254, [`leaf-mir`](Envelope.antt) equates the decoded callee's
  strict MIR addition with the X6 result. The upper bits of X0 do not matter.
- With less space, `leaf-trap` follows seven instructions through BRK,
  including the register save before the guard.

The source contract requires the low byte to be below 42. The wider arithmetic
domain does not relax that contract. For 255, `leaf-overflow` checks that
strict MIR addition has no result. The proof makes no claim about arithmetic
traps for out-of-contract calls.

[Stack.antt](Stack.antt) uses `enter-call` to establish the callee entry state
from the mapped BL. It composes the first eight instructions with either
`leaf-trap`, or `leaf-return` and the caller's six remaining instructions.
The caller still supplies 41. The result applies to these linked bytes.

## Changing the literal argument

The decoder in [Run.antt](Run.antt) recognizes MOVZ X0 with shift zero.
`mov-arg-step` proves the register update for every 16-bit literal. The
negative tests cover a different destination, shift and result.

[Literal.antt](Literal.antt) varies one instruction in the successful
call path. For any accepted caller body in the fixture grammar whose
argument is 0 through 254, `literal-mir` proves that the strict u8
evaluation with the linked callee agrees with the returned X6. The
callee's source contract can further restrict that range. The proof
fetches six instructions from the linked image, supplies the seventh
word from the literal, then fetches the remaining 23 instructions.
`literal-linked` checks the supplied word against the actual seventh
fetch. The resulting execution uses all 30 fetches from the signed file.

### One theorem for every contract input

[Range.antt](Range.antt) proves `contract-range` for every natural number
x below 42. It changes just the low literal byte in three modeled byte
lists (verdict prefix, app replay and caller body). The linked item
check, wire decoder and packed function parser must agree on x.
The source precondition is modeled as a gate on the decoded argument.
`contract-reject` excludes 42 while independently establishing that
the arithmetic alone would produce 43. This is a contract refusal,
without a runtime trap claim.

The seventh step reads the actual mapped instruction at the slid
literal PC, checks for MOVZ X0, preserves the high halfword and
substitutes the two low bytes encoding x. All other 29 instructions
use the linked image unchanged. The theorem gives X6 = x + 1, the
restored caller state and the final word map. `indirect-range` also
reads the entry PC from the rebased pointer. `original-range` recovers
the unchanged file inputs and execution at the fixture's own literal.

[Outcomes.antt](Outcomes.antt) extends this to both stack traps.
`indirect-outcome` starts from the pointer at `0x100028010 + z` after the
fixups. It requires an eight-byte aligned slide that fits the image,
a 16-byte aligned SP `s` in [208, 2⁶³), and any available byte count
`gap ≤ s`. The lower limit is `s − gap`. The proof splits on the two
thresholds in the execution table below and derives each guard decision.
With fewer than 96 bytes available, step seven fetches BRK and leaves
the incoming X0 intact. The literal substitution only applies at its
own PC. With 96–207 bytes the child traps with X0 = x. With at least
208 bytes X6 returns the decoded result x + 1.

All three paths give the entire modeled state (PC, SP, FP, LR, X0, X6,
GE and the word map), pointwise little-endian stack bytes and every
aligned eight-byte load. The trap paths establish the source evaluation
independently of the trap state. Only the return path equates that value
to X6. The basic word map accepts every write. The guarded version below
makes the writable stack interval explicit.

The variants are symbolic. The proof does not regenerate checksums,
certify new verdicts, re-sign files or prove a compiler emits exactly
this layout for every source change. It assumes the same layout,
call target, code outside the literal and source contract.

To check another argument, run the following from this directory with
the [native path prerequisites](../M7-path/).

```sh
python3 -B ../M7-path/check.py --literal 17
```

This builds a separate signed program with `--prove`, replays all nine
crates, and compares the interpreter and native exit code. The fixture
matcher permits only the argument byte to change in the caller body.
AnTT receives the unmodified verdict prefix and linked bytes. It checks
the same return, trap and byte-level stack theorems for each argument.
The negative checks include an adjacent fetch, a different MOVZ value
and a different MIR argument. The source contract permits 0 through 41.
Each run covers one build with this layout. Examples below use 41.

### Writable stack and early faults

[Saves.antt](Saves.antt) separates the logical stack limit `k` from
the bottom `floor` of a contiguous writable interval `[floor, s)`.
Both prologues save FP and LR **before** testing their logical limit.
The guarded trace checks the actual fetched STP opcode and requires
all 16 bytes of the pair to fit. The second check uses the state after
eight instructions, including the caller's branch and link.

| Condition in execution order | Result |
| --- | --- |
| Fewer than 16 writable bytes | Stop before the caller STP, with the entry state |
| Caller save fits, logical gap below 96 | Caller BRK |
| Caller guard passes, fewer than 112 writable bytes | Stop at the child STP with only the caller pair saved |
| Both saves fit, logical gap below 208 | Child BRK |
| Logical gap at least 208 and `floor ≤ k` | All three spill slots fit, and the call returns |

`guarded-indirect` proves that **16 bytes of writable reserve below k**
suffice for both saves, even when the gap above k is zero. The guarded
execution then agrees with all three outcomes of the rebased trace.
`pair-bytes` and `spill-bytes` check the byte bounds of the saves and
the three non-pair slots. When the reserve is smaller, `denied-first`
and `denied-second` describe the pre-instruction states at a refusal.

This is a permission check in the model. It reports where the first
disallowed save would start. It makes no claim about partial hardware
writes, exception delivery, guard-page mapping, or the actual reserve
provided by the Darwin runtime.

## Execution

[Stack.antt](Stack.antt) follows this same linked program for every entry
stack pointer `s` from 208 through 2⁶³−1 and every lower limit `k ≤ s`.
It uses the signed GE comparison proof at both guard instructions. The
initial FP, LR, argument, accumulator, GE condition and word map are arbitrary.

| Available bytes (s − k) | Steps | Outcome | Theorem |
| --- | --- | --- | --- |
| 0–95 | 7 | Caller reaches BRK after saving FP and LR | `outer-trap` |
| 96–207 | 15 | Child reaches BRK after saving its pair | `inner-trap` |
| 208 or more | 30 | Return to the incoming LR with X6 = 42 | `linked-return` |

On return the proof gives the entire modeled CPU state, including the
restored SP, FP and LR and the final memory map. The `linked-mir` theorem
equates X6 with the strict u8 result decoded from the two verdict functions.
Execution stops before fetching at the incoming return address. PC 1 models
a breakpoint and PC 0 an unsupported instruction. The checker also retains
the fixed-SP (4096) proofs and rejects one-byte errors in both sets of limits.

## A common image slide

[Slide.antt](Slide.antt) keeps the entry SP at 4096 and varies the image
slide. The physical PC drives instruction fetch. The trace supplies a list
of expected addresses. At each step `checked-trace` requires the actual PC
to equal the expected address plus the slide before it can use that word.
The executable spans must fit in 64 bits.

With 208 available bytes, `slid-return` gives the full state, including
the shifted return address left on the stack by the child. The `slid-mir`
theorem connects the returned X6 to the decoded MIR. With 95 and 207
available bytes, `slid-traps` checks both routes to the breakpoint.
These three checks use a fixed SP as a reference. The general
`linked-return`, `linked-mir`, `outer-trap` and `inner-trap` theorems
compose the same checked fetches in shorter blocks. The stack base, limit
and common image slide vary together. Each block proves the next physical
PC, including the backward BL, both branches to the breakpoint and the
return via the saved, shifted LR.

## Scope

The arithmetic model does not
require alignment. Actual execution assumes an ABI-aligned SP and accessible
storage for the register saves before each guard. An unmapped page may
fault before BRK.

Memory is an aligned word map. Only registers live on this path and the
observed GE condition are represented. [AddFlags.antt](AddFlags.antt) computes GE from the sign and overflow
of ADDS X6, X6, #1. It proves GE for a byte operand and checks the signed
and unsigned wrap boundaries separately.
The proof assumes the opcode interpretations, successful memory accesses,
private stack storage, correct extraction and unchanged text when loaded.
It excludes Darwin exception delivery and process startup. See the
[general slide and fetch checks](../M7-layout/) and [frame proofs](../M7-allocation/)
for related results under their own hypotheses.

## Stack writes

For every initial word map and every queried address, `footprint` gives the
final word at that address. With entry SP 4096 the caller saves FP and LR
at 4080 and 4088 before checking the limit. The child saves its pair at
3984 and 3992. The 95-byte and 207-byte budgets stop after the first and
second pair respectively. With 208 bytes the child also writes 41 and 42
at 3960 and 3952, then the parent writes 42 at 4056. All other words keep
their incoming values. This describes final memory in the word model.

One negative test moves both parent spill accesses from FP−24 to FP−32.
The result and restored registers agree, but the final word map differs.

### Frame bounds for variable stack and image addresses

For every input word map and queried word address, the linked execution
preserves the original value outside the following half-open intervals.
Here `S` is the entry stack pointer. These bounds cover final word values
under the same accessibility assumptions as the execution proof.

| Path | Possible changes | Lowest written word |
| --- | --- | --- |
| First guard traps | [S − 16, S) | Saved parent FP |
| Second guard traps | [S − 112, S) | Saved child FP |
| Normal return | [S − 144, S) | Child result spill |

The upper bound protects the caller's existing stack on all three paths.
The lower bound includes the save before each guard, even when that guard
fails. Negative tests include the saved LR at S − 8 in the protected region
or move the lower boundary onto the lowest written word.

### Byte view of the linked stack

[Bytes.antt](Bytes.antt) interprets each aligned word as eight little-endian
bytes. For a 16-byte-aligned entry SP it describes every byte after the
first guard traps, the second guard traps, or the call returns. The two
trap cases retain the register saves that precede each guard.

On return, `linked-load` pairs the strict MIR result with a readback
theorem for every eight-byte-aligned address. The [M7 memory reader](../M7-memory/)
recovers the low 64 bits of the final modeled word from the byte image.
The proof combines the seven stores at SP-relative offsets −16, −8, −112,
−104, −136, −144 and −40. It checks the final state of this call.
Intermediate faults, concurrent memory observations and unaligned reads
are outside the theorem.

### Calls through rebased pointers

[Pointer.antt](Pointer.antt) starts the caller and callee from the two
[rebased function pointers](../M7-fixups/) in the signed fixture. With an
eight-byte-aligned image slide, the pointer load and initial stack words
read the same modeled byte image. The caller theorem connects the checked
instruction fetches to the MIR result and final aligned memory reads.
The child theorem covers each input whose low byte is below 42.
Both trap paths also start from the rebased caller pointer and account
for the saved register bytes before BRK.

These are two entry scenarios. The call inside the caller still uses BL.
The proof assumes private, accessible stack storage separate from the image.
It models all 382 rebases in order and assumes the remaining loader work
is correct. Negative checks swap the two slot addresses independently.


### From the verdict to the return state

`indirect-verdict` starts at the caller address read from the rebased
pointer slot. For one execution with at least 208 bytes available, it
relates the result decoded from the verdict prefix to X6, proves the
return PC and LR equal the incoming LR, restores SP and FP, and gives
the final modeled register and word state. It also checks any aligned
eight-byte read of the returned stack image and preserves each word at
or above the incoming SP. The register model covers only the registers
used in this trace. The remaining verdict units are checked by Python.
