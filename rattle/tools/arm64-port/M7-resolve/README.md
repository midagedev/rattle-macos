# M7.8 · Closing a direct call in the Rattle machine

Run `ANTT=/path/to/antt python3 -B check.py` here. The checker uses one
thread and a fresh project, checks 40 declarations from source, and requires
11 deliberately changed proofs to fail. It compares the two IDs in the
example with the packed fixture and the independent ItemId calculation
from [M7-mir-step](../M7-mir-step/boundary.py). No compiler build is needed.

[Lib.antt](src/Lib.antt) composes [M7-denotation](../M7-denotation/) with
the upstream [program](../../../logic/semantics/denotation/src/Program.antt),
[thread](../../../logic/semantics/machine/src/Thread.antt) and
[machine](../../../logic/semantics/machine/src/Machine.antt) relations.

* `main-enter` and `leaf-enter` normalize the program's actual lookup,
  instantiation, local layout checks, result check and frame reservation
  for the two non-generic functions. Neither needs a table reservation.
* `from-call` takes a checked `OneCall` at the program's context. The
  witness schedules thread 0, enters main, reserves its frame, enters
  the library, reserves the second frame, returns through the saved
  continuation, returns to the initial caller and halts. Its seven steps
  preserve the initial world and yield an empty event trace.
* `from-fault` takes a checked `FaultCall`. A strict arithmetic failure
  reaches a fault node after the second reservation, before either return.
* `success` and `arithmetic-fault` construct those premises from the
  strict byte operator for both addition and subtraction. Each operand is
  below 256. The successful case takes the actual value given by
  `int_binary`. The failure case requires its result to be absent.

For an arbitrary program, supply the two relevant lookups and
`initial_memory p placement ≡ done m`. Unrelated functions, statics,
target and foreign code remain arbitrary. For a concrete closed program,
`table` and `lookup` resolve distinct IDs, with no statics or foreign
implementation. The examples instantiate the recorded main and next IDs
for 41 + 1, then exercise the separate failure cases 255 + 1 and 0 − 1.

## What the result says

The conclusion uses the upstream existential `MayEnd` with the entry
invocation, outcome and empty trace. It does not imply determinism, fairness
or termination of every run. Both reservation sites in `Route` also permit
stack exhaustion. `Endings` witnesses the second such alternative along
with the ordinary result or arithmetic fault. The machine leaves the exact
stack budget to the backend. An arithmetic fault in this semantics does
not prescribe a particular CPU trap.

This project does not decode an executable or prove the complete program's
function map. To apply the generic theorem to an artifact, tie its checked
MIR functions to the two lookups, supply valid initial memory, and
establish the machine-code correspondence separately. The example has
no static objects and uses only the two selected functions.
