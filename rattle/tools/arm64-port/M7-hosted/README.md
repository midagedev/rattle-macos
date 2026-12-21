# M7.6 · A linked Rattle → C → Rattle register transfer

On Apple Silicon with Xcode command line tools, use a native compiler built
with the M6 hosted import path.

```sh
ANTT=/path/to/antt python3 -B check.py --compiler /path/to/rattle-aarch64-macos
```

This runs [the transitive FFI test](../M6-object-ffi/transitive.py) with
`--library-crates helper`. Two modules declare the same C function. The test
calls each in turn in separate executables and checks that each returns 42.
For retained outputs, use `--retained DIR` containing `first` and `second` to
check only their machine code and proofs.

## What is checked

The [Apple adapter emitter](../../../compiler/backend/abi/ffi/adapters/src/code.rt)
saves the incoming argument registers before setting up the foreign call.
The checker reads all 47 adapter instructions in each linked executable plus
the two instructions of the C leaf. It requires the exact register choices
and control flow of this scalar fixture. The [field certificates](Fields.antt.in) use the raw
words in address order. AnTT checks opcodes, register fields, stack
adjustments, signed displacements and the UBFM bit range. For fixed
instructions such as RET it checks whole words. It checks both the BL
target and the unused overflow branch destination. Different valid code shapes need separate review.

* [Layout](src/Lib.antt) proves the stack-limit comparison succeeds, the
  foreign SP is 16-byte aligned and 192 bytes below entry, the argument and
  X19 reload addresses match the frame coordinates, and SP is restored.
* The generated AnTT target proof uses the linked BL word and the address
  of `_invoke`. The accepted leaf is UBFM (LSL #1) followed by RET.
* The generated transfer proof applies the twenty saves and the result
  store in order to one arbitrary [byte memory](../M7-memory/src/Lib.antt).
  Its statement reads spill values, offsets and reload distances directly
  from the words via AnTT field functions. Python computes numeric proof
  hints, which the kernel must match to the decoded expressions. Frame
  alignment, room, the address range and the limit are explicit premises.
  For arbitrary 64-bit incoming registers, the C argument equals entry X0,
  the Rattle result X6 equals twice that input modulo 2^64, and the reloads
  recover entry X19, X29 and X30, including the caller's return address.
* Eleven instruction corruptions per executable must fail decoding.
  AnTT must also reject a legal D7 spill redirected over saved X0, an
  unchanged-result claim and a claim that RET reloads the old frame pointer.
  Six more mutations bypass Python decoding to challenge the field proofs
  directly, including the stack size, pair register and BL sign bit.

## Boundary

This is a local proof under a checked instruction template. Python, nm and
otool supply the symbol addresses, raw words and their positions. The
instruction-to-operation template is still trusted. AnTT checks the actual
fields against that template and checks the arithmetic and byte claims. It assumes ordinary
A64 instruction semantics, including BL/RET, the declared register mapping,
an aligned low-half entry SP with 192 writable private bytes below it,
X27 at or below the final SP, and stable executable code. The saves start
before the stack-limit check. This result excludes overflow, asynchronous
interference, general C callees, other signatures, callbacks, the caller's
path to the adapter and the loader. It does not establish whole-program ABI
correctness.

## Nine arguments across registers and the C stack

```sh
ANTT=/path/to/antt python3 -B ninth.py --compiler /path/to/rattle-aarch64-macos
```

[The helper](ninth/helper.rt) calls a C leaf with eight distinct constants
and one variable u64. The executable checks 42 and the maximum u64. A second
build deliberately returns the eighth argument and must fail the application
check. A separate C variant verifies all eight leading values before
returning the ninth. This runtime control accepts the original call and
rejects swaps 1↔2, 6↔7 and 7↔8. Use `--retained /path/to/ninth` for the
proof alone with the original two-instruction C leaf.

AnTT checks 32 helper words, 56 adapter words and the two linked C words,
including both BL destinations and all three overflow branches. The
[stack proof](ninth/Stack.antt.in) assumes a low-half aligned helper SP,
352 private writable bytes under that SP and X27 no higher than their base.
It derives the two aligned call sites and successful stack checks. The
byte proof starts just after the helper saves its frame pair. For any u64
input it follows 27 stores in order, allowing arbitrary values in the
adapter saves unrelated to the first six arguments. It checks the helper's local spill, the ninth argument at
Rattle outgoing SP+16, its relocation to C SP+0, the C load, the result
slot at C SP+16 and the final X6 reload by the helper. The argument and
result slots at offset 16 belong to different frames.

The same theorem reads the MOVZ immediate fields for arguments 1–8.
The first six reach the adapter in X0–X5. The next two arrive at Rattle
outgoing SP+0 and SP+8. It proves the eight C argument reloads from the
same byte memory hold 1 through 8 in X0–X7 at the call. The positions and
destinations of those instructions are guarded by the exact linked words.
The proof specializes to these eight constants and an arbitrary ninth u64.

Seven negative proofs cover the caller slot, adapter source and destination,
C load, result reload, register choice and insufficient stack space. The
five memory mutations bypass the exact instruction guards. Another 28
negative proofs swap every pair of MOVZ immediates while keeping their
destination registers and bypassing the word guards. Full control-flow
execution and the separate C runtime control are outside the proof.
The shared extraction and instruction-model assumptions above still apply.

### Symbolic adapter entry

The same command also checks [a separate theorem](ninth/Symbolic.antt.in)
starting at the adapter, independent of the helper's constants. The first
six arguments are arbitrary 64-bit values in incoming X0–X5. Three loads
from the incoming byte memory at SP, SP+8 and SP+16 supply arguments 7–9.
These values may repeat. The incoming X6–X8 registers are unrelated to
those stack arguments. The frame lemma requires aligned incoming SP,
208 private writable bytes below it, the 24 bytes of stack arguments in
the low address range and X27 at or below SP−208.

The theorem uses the same linked adapter and C leaf. It proves the C X0–X7
loads deliver the first eight values in order, the C load at the new SP
delivers the ninth, and the adapter reloads that result into X6. It also
proves the X19, X29 and X30 reloads recover their incoming values.
The statement takes its source registers and offsets from the instruction
fields. The exact-word checks still fix opcode classes, reload destinations
and control flow. The symbolic result generalizes the inputs to this
specific adapter and leaf, without assuming that another caller or C
implementation follows this path.

A separate negative run omits the helper theorem and word guards.
It rejects ten corruptions covering swapped register saves, swapped
register and stack reloads, the ninth argument, C argument slot, leaf
load, result reload, and the saves of X19, X29 and X30.

## Mixed-width arguments in both directions

```sh
ANTT=/path/to/antt python3 -B mixed.py --compiler /path/to/rattle-aarch64-macos
```

The [Rattle helper](mixed/helper.rt) and [C bridge](mixed/bridge.c) call
one another with eight u64 arguments followed by four stack arguments.
The executable checks all four stack values in each direction, including
high bits. Swapping the last two at the Rattle call must produce status 1.
Swapping them only at the C call must produce status 2. The original must
return 42. Use `--retained /path/to/mixed` for the proof alone.

| Argument | Width | Rattle stack byte | Darwin stack byte |
| --- | --- | --- | --- |
| 9 | u32 | 16 | 0 |
| 10 | u64 | 24 | 8 |
| 11 | u32 | 32 | 16 |
| 12 | u32 | 40 | 20 |

For each direction the checker extracts the four consecutive load/store
pairs from the linked adapter. AnTT checks [the instruction fields](mixed/Fields.antt),
the BL destination and [the byte transfers](mixed/Transfer.antt.in). For
arbitrary values of the indicated widths it proves all four arrive in
the specified slots, the u64 and final u32 are aligned, and bytes in the
four-byte gap after argument 9 remain unchanged. Python checks that only
register loads occur between the copies and BL. Six negative proofs per
direction cover width, source and destination offsets, and the base register.

This local result starts at the first copy with X7 pointing at the incoming
arguments and SP at the outgoing frame. Both must be 16-byte aligned with
the outgoing base at least 48 bytes below the incoming one. It assumes
valid private stack memory and stable executable code. It excludes the
export trampoline and runtime entry, register arguments, native C execution
and result conversion. The executable tests exercise those paths.
