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
