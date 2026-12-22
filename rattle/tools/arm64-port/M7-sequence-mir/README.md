# MIR call sequences

Run the portable check from this directory with a retained typed validator project
and its matching MIR verdict. ANTT selects the checker. The twelve mutations use
the 78-call matrix fixture.

```sh
python3 -B check.py "$build/prove/sample.mir" "$build"/validation.*/proof/portable --mutations
```

An optional `--manifest FILE` cross-checks a separate proposal with calls in
source order. The MIR reader accepts single unsigned tests or the paired
short-circuit form emitted for the first four matrix clauses. Each call takes
one or two literal integers of the same width and returns an integer of that
width or a Boolean. The final status and mismatch codes fit a byte.

* SequenceProof checks the complete directory, entry ID, local layout, every
  instruction and literal, branch nesting, absolute call offsets and referenced
  IDs against the verdict pages. Python proposes witnesses. The PC field is
  for the separate ARM64 checker.
* SequenceTree constructs the corresponding Rattle syntax. The native validator
  additionally stages SequenceDecoded to require that the upstream decoder
  yields this exact tree from the retained entry body.
* SequenceRun checks the actual Rattle interaction tree for all contexts,
  assuming each leaf has its stated meaning. Runs exposes each call and
  continues with its proved reply. This includes the two nested exits in each
  short-circuit pair. The success case ends in a pure return. The mismatch
  branches are checked as bytes and syntax without a mismatch execution claim.

* SequenceEnter proves function lookup and the entry prologue. SequencePath
  lifts the interaction trace to the upstream machine. Each call uses three
  thread actions. Entry, reservation and the final returns add four, giving
  238 actions for the matrix. SequenceClaim derives uniqueness of successful
  returns and the empty event trace. A valid initial placement gives existence.
  The postcondition needs an independent IsCorrect proof.
* SequenceJoin specializes this to the loaded and linked programs using the
  native proofs of decoding, admissible call signatures and leaf semantics.
  Stack exhaustion can still abort before a successful return. There is no
  claim that a contract for a different platform applies to Darwin.

The portable check uses the installed project mounts and verifies imports
without cache on the positive run. It does not run the native grammar, discharge
the leaf assumptions, or establish physical execution.
