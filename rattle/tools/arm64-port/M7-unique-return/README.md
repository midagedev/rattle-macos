# Unique returned values in the Rattle machine

Run `ANTT=/path/to/antt python3 -B check.py` in this directory. The check
uses one thread, a private source tree and no proof cache. It checks the
positive modules and then requires six separate type errors in
[Reject.antt](Reject.antt). No compiler build is needed.

[Unique](src/Results.antt) quantifies over **every** successful return of
the specified program and entry, including every placement, trace and
finite schedule admitted by the upstream [machine](../../../logic/semantics/machine/src/Machine.antt).

```text
Unique p a v = (w : Value) (trace : List Event) →
    MayEnd p (start-call a) (returned w) trace → (v ≡ w) × ([] ≡ trace)
```

[Examples](src/Examples.antt) pairs this statement with the existing
existence witnesses for `next(41)` and `next(next(40))`. Each can return
42 and can also run out of stack. [PairExamples](src/PairExamples.antt)
uses the same proof for addition, bitwise OR and maximum selection. The
negative controls change a returned byte, a dependent call's input, three
operations and the type of exhaustion.

## Why alternative schedules preserve the result

* [Invariant](src/Invariant.antt) generalizes the single-thread argument
  of [Seven](../../../logic/guarantees/tests/src/Seven.antt). A finite
  witness permits only calls, frame reservations and returns. Its counter
  counts thread actions. The induction handles arbitrary scheduler steps
  including pauses. There is no spawn, external request or memory access
  on these paths. The last return can halt only with the designated value.
* [Initial](src/Initial.antt) proves that successful initialization produces
  no blocks eligible for the final thread-local cleanup step. It covers
  both static allocation passes for arbitrary programs and placements.
  Empty static lists are unnecessary.
* [Results](src/Results.antt) proves `classify` for every finite terminal
  run from a successful placement. The trace is empty and the outcome
  is either the expected return or `aborted stack_overflow`. Impossible
  initialization has no start. Undefined initialization starts at a
  halted fault and cannot reach a return. This is why `Unique` needs no
  assumption of successful initialization. Existence still needs a
  successful placement and an execution witness.

There is no termination, fairness, physical stack or platform guarantee
in this result. It adds no host or foreign-call axiom. Connecting the
specified program to bytes, an actual linked image, its launch conditions
and a host exit status requires the other validator proofs.

## Native helper contracts

[modules(imports, twice=False, pair=False)](unique.py) returns module
names and source strings. Pass the native validator's import rewriter as
`imports`. It must map A64Resolve to VResolve and A64Dispatch modules to
their native counterparts. The helper uses the same upstream logic as
the portable project. It writes no files, invokes no checker and omits
all examples. The caller must stage and check the returned modules.

| Native module | Inputs and conclusion |
| --- | --- |
| VUniqueInvariant | `all` transports `Good` along any upstream `Steps` derivation for a fixed program and expected value. |
| VUniqueInitial | `initial-clean p place` proves `Safe Clean (initial_memory p place)`. It constrains only successful results. |
| VUniqueResults | `unique p a n v path` derives `Unique p a v` from a `Finishes` witness at the initial thread. `classify` also takes the successful placement, start and terminal step witnesses. |
| VUniqueOne | `one p a id x minus c v main-at leaf-at both` requires both function lookups and the unary `OneCall` at the program context. It proves `Unique p a v`. |
| VUniqueTwice | Enable `twice=True` and supply VTwoCalls. `twice p a id x minus c y z main-at leaf-at xb yb cb left right` uses byte bounds on x, y and c plus both strict operation equations x → y → z. It proves `Unique p a (byte z)`. |
| VUniquePair | Enable `pair=True` and supply CallPair. `pair p entry id a b g v main-at open-child both` needs the caller lookup, the actual `enter` equation for the two-operand target g and CallPair.OneCall at the program context. The equation can come from VProgramPair.open-child. It proves `Unique p entry v`. |

The corresponding `one-path`, `twice-path` and `pair-path` take the same
arguments and produce the `Finishes` witnesses for 7, 10 and 7 actions.
