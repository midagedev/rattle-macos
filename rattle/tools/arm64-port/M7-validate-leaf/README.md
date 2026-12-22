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
This is a strict arithmetic result. No wrapping or stack-shortage behavior
is claimed.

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

## Evidence and assumptions

The fixture executed both operations for constants 1, 7, 130 and 255.
All eight linked leaves and the retained `mylib::next.thunk` from M7-path
passed. The latter still needs the same independent source and symbol
binding. Thirty-two negative tests changed opcode, flags, immediate, shift,
registers, guard, branch class, frame, restore, return, extent or MIR data.

The model assumes ordinary aligned 64-bit stack cells, a writable private
frame, immutable executable code, valid return address and ABI register
inputs. Word cells abstract byte memory. It tracks only the observed
registers and GE. The reserved unsupported-instruction transition is
unreachable on the proved path. nm, otool, loader and correspondence of
the instruction model to hardware remain trusted. This project does not
establish that the compiler consumed a particular MIR artifact.
