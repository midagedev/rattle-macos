# M7.2 and M7.8 translation validation of baseline u8 leaves

Run on Apple Silicon from this directory with Xcode command line tools.
Set `RATTLE_BIN` and `ANTT` to absolute paths.

```sh
work=$(mktemp -d)
bash ../../rattle-mac/build.sh crates --self-link -o "$work/leaf"
python3 -B check.py "$work/leaf"
# Also check a retained executable from M7-path, when available.
python3 -B check.py "$work/leaf" --proved /path/to/trace/p
```

## What is checked

Given an independently supplied MIR literal `c` and the list of 17 linked
instruction words at a symbol, `Accepted c words` requires an unsigned byte
literal and equality to the complete template. Two fields vary. ADDS or
SUBS X6, X6, #c carries the literal. An unconditional B at index 5 may have any
26-bit displacement. The stack guard skips this branch on the proved path.
All other fields, including spill offsets, RET register and list length,
are fixed.

`validate` proves `Returns c words` for **every accepted list**. It runs
16 instruction fetches by the current PC, from offset zero through RET.
The state follows [M7-execution](../M7-execution/Leaf.antt). PC is a byte
offset until RET installs the absolute LR. X0 may have arbitrary high bits.
For entry SP `s`, X27 stack floor `k` and argument `x`, the premises are

- `s < 2^63` and `k + 112 ≤ s`
- `(x % 256) + c < 256` for strict addition or `c ≤ x % 256` for subtraction

The result has X6 equal to the sum or difference, X0 unchanged, GE true and SP, FP and
LR restored. Its memory is exactly the four word-cell updates in `final`.
The `frame` corollary proves all caller cells at or above entry SP unchanged.
This is a strict arithmetic result. Wrapping is excluded.

## Interface

Mount this directory as `ValidateLeaf` in an AnTT project with `native` and
`std`. The [external test](check.py) imports the public API.

```text
from ValidateLeaf use Accepted, Returns, validate
```

The expression `validate c words proof` has type `Returns c words` for
`proof : Accepted c words`. Concrete accepted lists admit `(refl, refl)`.
[validate.py](validate.py) exposes `linked_words(executable, symbol)` and
`certificate(name, words, constant)`. The latter returns AnTT source. Only
successful checking certifies the result. The checker supplies literals
from a fixture table independently of word extraction. The caller must
bind the literal to the actual MIR operation, the symbol to that function
and the list to the loaded instructions.

The common interface is `validateOp sub c words proof`, which proves
`ReturnsOp sub c words` from `AcceptedOp sub c words`. A false Boolean
selects addition and true selects subtraction. The original addition
interface remains available. The subtraction aliases are `AcceptedSub`,
`ReturnsSub` and `validateSub`. Use `subtract=True` with `certificate`.
The shared `frameOp` theorem preserves caller memory for both operations.

## Stack shortage

The optional `TrapAt words base target ins` predicate checks the signed
B displacement at offset 20 against the address of `_overflow` and requires
BRK #0 there. The leaf entry is `base`. Use `Image(path).trap(symbol)` as
the `trap=` argument of `certificate`. The theorem
`validateTrap sub c words ok base target ins site` proves `Traps` from
the ordinary acceptance proof and this extra predicate. `slideTrap`
transports the predicate across a common nonwrapping slide.

For 112 ≤ SP < 2⁶³, floor ≤ SP and SP < floor + 112, five steps reach
the B. The dispatcher fetches it at the current PC and fetches the
external instruction at the decoded target. The event records the
breakpoint and pre-exception state. SP and FP equal entry SP − 16, LR
is unchanged and X6 holds entry SP − 112. Only saved FP and LR cells
have been written. The `trapFrame` theorem preserves the other frame
regions. This assumes that the initial 16 bytes below SP are writable
even when the floor check fails, and that the supplied handler is a
distinct, aligned, executable word in the same immutable image. The
test reads its linked bytes without triggering an operating system
exception. Darwin's handling of BRK is outside the model.

## Evidence and assumptions

The fixture executed both operations for constants 1, 7, 130 and 255.
All eight linked leaves and the retained `mylib::next.thunk` from M7-path
passed. The latter still needs the same independent source and symbol
binding. A synthetic
backward B additionally exercises signed displacement. Forty-two negative tests changed opcode, flags, immediate, shift,
registers, guard, branch class, frame, restore, return, extent, MIR data,
handler, entry or branch target.

The model assumes ordinary aligned 64-bit stack cells, a writable private
frame, immutable executable code, valid return address and ABI register
inputs. Word cells abstract byte memory. It tracks only the observed
registers and GE. The reserved unsupported-instruction transition is
unreachable on the proved path. nm, otool, loader and correspondence of
the instruction model to hardware remain trusted. This project does not
establish that the compiler consumed a particular MIR artifact.

## Wider unsigned immediates

Run `python3 -B wide.py` with the same environment as above to generate,
build, execute and check 24 more functions. Pass `--build NEW_DIRECTORY`
to keep the sources and executable. Recheck it later with
`python3 -B wide.py --executable NEW_DIRECTORY/wide`.

[ValidateLeaf.Wide](src/Wide.antt) accepts strict addition and subtraction
of an unsigned literal in u16, u32 and u64. The literal must fit the
type and either fit 12 bits or be a 12-bit value shifted left by 12.
The decoder proves both immediate forms recover the literal, operands
and operation. Constants such as 4097 that need an X17 materialization
and a register operation are outside this template.

`validateWide bits sub c words ok` takes
`ok : AcceptedWide bits sub c words` and returns `ReturnsWide bits sub c words`.
The concrete certificate is `(refl, refl, refl, refl)`. The width is the
number of bits. `sub` is true for subtraction. In addition to the stack
premises above, the input must fit a 64-bit register. With
`v = x % (2 ^ bits)`, `SafeWide bits sub x c` requires either
`v + c < 2 ^ bits` for addition or `c ≤ v` for subtraction.

There are 17 words and 16 executed instructions with a UBFM mask on u16
and u32. The u64 body has 16 words and executes 15. The result in X6 is
exact, and GE reflects signed comparison, including when the high bit
of the unsigned operand is set. `frameWide` preserves caller cells and
`validateTrapWide` accepts the same additional handler evidence as
`validateTrap`. All stack, symbol and external assumptions above still apply.

The native fixture completed 114 calls covering boundaries, high signed
bits and shifted immediates. AnTT accepted all 24 linked return and trap
certificates and rejected 68 changes of words or claims. These include
a shifted literal representable in ADDS and SUBS but outside u16.

## Two unsigned arguments

Run `python3 -B pair.py` to build and execute eight baseline leaves of
the form `x + y` and `x - y` for u8, u16, u32 and u64. The test checks
the linked instruction words, then runs those same words in small
assembly wrappers with arbitrary high bits on narrower arguments. The
wrapper gives the stack guard exactly 112 bytes. It checks X0, X1, X6,
X17, GE, SP, FP and the X27 floor on return.

[ValidateLeaf.Pair](src/Pair.antt) uses `pair (cpu ...) y t` for the
original projected machine plus X1 and X17. For
`ok : AcceptedPair bits sub words`, `validatePair bits sub words ok`
proves `ReturnsPair bits sub words`. A concrete certificate uses
`(refl, refl)`. Both inputs must fit 64 bits and their low `bits` values
must satisfy the corresponding strict unsigned operation. No upper-bit
normalization by the caller is required. The narrow forms mask both
operands and execute 20 of 21 words. The u64 forms execute 18 of 19.

The proof follows the two spills to SP − 40 and SP − 48, the reloads
into X6 and X17, the register ADDS or SUBS, and the result spill and
reload at SP − 56. X0 and X1 are preserved. X17 contains the normalized
second operand on return. `validateGE` connects GE to the sign of the
mathematical sum or difference of signed 64-bit register interpretations,
including signed overflow. `framePair` protects caller memory.
`validateTrapPair` also shows the second argument and scratch register
are unchanged before dispatch to BRK.

All 32 calls from the generated Rattle program passed. The wrappers
checked 16,633 additional direct calls. The proof check admitted 40
concrete declarations and rejected 96 altered instruction lists. These
standalone tests use nm and otool to select words and exercise the ABI.
The separate [symbol proof](../M7-symbols/) and MIR binding are required
to associate that evidence with a particular verdict.

## Compose a zero-argument entry and a strict u8 leaf

From this directory, run `python3 -B call.py /path/to/trace/p` on the
retained signed [M7-path](../M7-path/) example. The defaults check
`app::main.thunk` calling `mylib::next.thunk` with argument 41 and adding
one. Pass `--argument`, `--constant`, `--subtract` or `--callee` to check a
different build with this shape.

[ValidateLeaf.Caller](src/Caller.antt) checks the entire 15-word caller.
`AcceptedCaller arg pc dst caller` requires an unsigned byte literal,
room for the code in the address space, exact instruction template and
a signed BL displacement from pc + 32 to dst. The concrete proof is
`(refl, refl, refl, refl)`. `slideCaller` transports this predicate under
a common nonwrapping slide.

`validateCall arg pc dst caller sub c leaf ok child` composes caller
acceptance and the 17-word strict leaf's `AcceptedOp` certificate. It
follows eight caller instructions through MOVZ and BL, then reuses
`validateOp` for 16 child steps, then executes the six remaining caller
instructions. The machine uses relative PCs inside each function and
absolute PCs across calls. BL saves pc + 36 in LR. The caller resumes
only at that address. The resulting X6 is the strict unsigned byte sum
or difference. X0 contains the literal. LR, FP and SP are restored and
the final PC equals the original LR. `callFrame` protects caller cells.

The caller needs 96 bytes and its child another 112. The return theorem
assumes 208 bytes available and `Safe sub arg c`. The failure theorems
use the respective `TrapAt` certificates and require no arithmetic safety.

- `validateCallerTrap` covers less than 96 bytes available.
- `validateChildTrap` covers 96 through 207 bytes available and retains
  the actual BL link in the saved child frame.

On shortage, entry SP must still be numerically at least 96 or 208,
respectively, and the initial frame record of each entered function
must be writable. The other frame and exception assumptions above apply.

The retained example went from 0x100004070 to 0x100004010, returned 42
and had both guard branches pointing to 0x1000041a0. The test also checks
two synthetic layouts using forward and backward calls, giving 24 concrete
declarations in all. All 23 changed claims and instruction lists failed.
The standalone check compares the process exit code after verifying the
signature. Neither the process bootstrap nor exception handling is proved.
Matching the lists to a consistent executable image and to verdict MIR
remains the role of [M7-validate](../M7-validate/).

## Little-endian memory and SP alignment

[ValidateLeaf.Bytes](src/Bytes.antt) specializes the word-cell proof to
the [little-endian byte model](../M7-memory/). External projects using
this module must mount DarwinMemory from M7-memory and DarwinFrame from
M7-frame-preservation. The other modules do not import these libraries.

`validateMemory arg pc dst caller sub c leaf ok child target ins mainSite leafSite`
takes the same caller, leaf and two trap certificates. It yields
`CallMemory` with three projections. Each starts with arbitrary valid byte
memory, 16-byte aligned SP and 64-bit FP and LR, plus the corresponding
stack premises above. Only the return case requires arithmetic safety.

- `returning` follows the caller through BL, both frame records, both
  argument and result loads in the child, the caller result load and both
  LDP restores. It checks SP on entry to all 30 executed instructions
  and after return. It relates the final machine memory to the seven
  little-endian writes at every aligned 64-bit address.
- `outerFailure` checks SP through the caller guard, B and BRK. Only
  the caller FP and LR are saved.
- `innerFailure` checks the caller through BL and the child through its
  guard, B and BRK. Both frame records are saved, including the BL link.

Each `Snapshot` proves that all bytes remain in range, every aligned load
equals the corresponding word and every byte outside the affected interval
is unchanged. Relative to the original SP, the intervals are
[−16, 0) after the caller save, [−112, 0) after the callee save,
[−136, 0) after the argument spill and [−144, 0) after the result
spills. The model leaves stale stack bytes in these intervals after
return. It assumes private, valid memory and sequential execution with
no faults or interfering writes. It does not assume an initial byte
layout for the saved register values.

The same `call.py` run instantiates the memory theorem for all three
layouts. It also reads distinct low and high saved bytes, both frame
records, spills and adjacent sentinel bytes. The combined test admitted
38 declarations without holes and rejected 35 mutations, including the
23 machine controls above, eleven altered byte claims and an SP aligned
only to eight bytes.

## Entry calls after an image slide

[ValidateLeaf.Slide](src/Slide.antt) proves `Slides` for an accepted
caller, child and two branch sites. It permits an arbitrary nonnegative
slide preserving four-byte instruction alignment and the 64-bit address
bounds. The slid BL reaches the slid child and writes the slid caller
address plus 36 to LR. `AtSlide` carries the resulting return, stack,
byte-memory and trap proofs, including the updated saved link value.
The final RET still restores the original incoming LR.

[FetchSlide.antt](FetchSlide.antt) is an external template staged as
`Validate.FetchSlide` in [M7-validate](../M7-validate/). It uses the
staged image's actual `checked-word`, with the slide applied to both the
segment mapping and physical PC. `samePolicy` proves that the bounds,
permission and alignment checks give equal optional reads. `sameRead`
checks all four little-endian file offsets. `sameFetch` lifts equality
to every word list length.

The stronger `mappedCall` theorem requires the original text bounds and
entry alignment, the accepted templates and both trap sites. For any
`z % 4 = 0` and `vm + vm-size + z ≤ 2^64`, it supplies

- successful RX fetches for every caller and child instruction,
  including the separately addressed guard branches
- a successful fetch of BRK #0 at the slid handler
- a complete call certificate using the lists fetched at the slid PCs

The bound covers the mapped __TEXT segment used here. The proof assumes
that its file-backed bytes are immutable. It does not verify the loader,
choose a slide or establish placement of unrelated mappings.

Run `python3 -B slide.py /path/to/staged-entry-project` with an existing
M7-validate entry project and `ANTT` set. The script works on a private
copy. It checks the universal claim and specializes to 16 KiB and 1 GiB
slides. The retained 172 − 130 entry returned 42 at both addresses in the
model. Negative cases cover stale PCs, incorrect link, result and final
return, an unaligned fetch, odd slide and address overflow.
