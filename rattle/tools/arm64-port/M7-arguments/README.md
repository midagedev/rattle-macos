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
of that prologue. The function body and epilogue are separate obligations.
